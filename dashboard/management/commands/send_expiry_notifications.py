"""Daily expiry notifications (F4).

Stages, each sent once per user, document and expiry date:
  * DAYS_30 - expires in 8-30 days
  * DAYS_7  - expires in 0-7 days (including today)
  * EXPIRED - expired within the last PORR_EXPIRED_LOOKBACK_DAYS days (default 30), so an
              old backlog of long-expired documents does not flood users on the first run

Date windows (not an exact day) mean a missed daily run is caught up the next day.
Recipients: active UORM users of the document's active departments, and active
BORG/SORG heads of the active divisions those departments belong to.

In-app notifications are always created. When EMAIL_HOST is configured, each
recipient also receives one summary email per run for their new notifications.
Schedule daily (e.g. 08:00) - see deploy/windows/register_tasks.ps1.
"""
import logging
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import User
from dashboard.models import ExpiryNotification
from documents.models import Document
from organization.models import Department

logger = logging.getLogger("porr.security")
Stage = ExpiryNotification.Stage


def _stage_for(validity_date, today, lookback_days):
    days = (validity_date - today).days
    if 8 <= days <= 30:
        return Stage.DAYS_30
    if 0 <= days <= 7:
        return Stage.DAYS_7
    if -lookback_days <= days < 0:
        return Stage.EXPIRED
    return None


def _message(document, stage, today):
    days = (document.validity_date - today).days
    when = document.validity_date.strftime("%d %b %Y")
    if stage == Stage.EXPIRED:
        return f'"{document.name}" expired on {when}. Please arrange a renewal or update its validity.'
    if days == 0:
        return f'"{document.name}" expires today ({when}).'
    return f'"{document.name}" will expire in {days} day{"s" if days != 1 else ""} on {when}.'


def _recipients(document):
    department_ids = [d.pk for d in document.departments.all() if d.is_active]
    if not department_ids:
        return []
    users = list(User.objects.filter(is_active=True, role=User.Role.UORM, department_id__in=department_ids))
    division_ids = set(Department.objects.filter(
        id__in=department_ids, is_active=True, division__is_active=True,
    ).values_list("division_id", flat=True))
    if division_ids:
        users += list(User.objects.filter(
            is_active=True, role=User.Role.DIVISION_HEAD,
            division_id__in=division_ids, division__is_active=True,
        ))
    return list({user.pk: user for user in users}.values())


class Command(BaseCommand):
    help = "Create 30-day, 7-day and expired notifications (in-app, plus email when SMTP is configured)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would be created; change nothing.")

    def handle(self, *args, dry_run=False, **options):
        today = timezone.localdate()
        lookback = int(getattr(settings, "PORR_EXPIRED_LOOKBACK_DAYS", 30))
        documents = Document.objects.filter(
            workflow_status=Document.WorkflowStatus.APPROVED,
            is_deleted=False,
            is_discontinued=False,
            validity_date__gte=today - timedelta(days=lookback),
            validity_date__lte=today + timedelta(days=30),
        ).exclude(validity_mode=Document.ValidityMode.NA).prefetch_related("departments")

        created_by_user = defaultdict(list)
        created = 0
        for document in documents:
            stage = _stage_for(document.validity_date, today, lookback)
            if stage is None:
                continue
            message = _message(document, stage, today)
            for user in _recipients(document):
                if dry_run:
                    self.stdout.write(f"would notify {user.cif_number}: [{stage}] {message}")
                    continue
                notification, was_created = ExpiryNotification.objects.get_or_create(
                    recipient=user, document=document, expiry_date=document.validity_date, stage=stage,
                    defaults={"message": message[:500]},
                )
                if was_created:
                    created += 1
                    created_by_user[user].append(notification)

        emailed = self._send_emails(created_by_user) if not dry_run else 0
        self.stdout.write(self.style.SUCCESS(
            f"Expiry notification job completed for {today}: {created} new notification(s), {emailed} email(s) sent."
        ))

    def _send_emails(self, created_by_user):
        if not getattr(settings, "PORR_SEND_EMAIL", False):
            return 0
        sent = 0
        site = getattr(settings, "PORR_SITE_URL", "")
        for user, notifications in created_by_user.items():
            if not user.email:
                continue
            lines = [f"- {n.message}" for n in notifications]
            body = (
                f"Dear {user.get_full_name() or user.cif_number},\n\n"
                "The following policy documents in the IDLC Policy Risk Register need your attention:\n\n"
                + "\n".join(lines)
                + (f"\n\nOpen PoRR: {site}/dashboard/" if site else "")
                + "\n\nThis is an automated message from PoRR. Please do not reply."
            )
            try:
                send_mail("PoRR: policy documents expiring", body, None, [user.email], fail_silently=False)
            except Exception:
                logger.exception("Expiry email to %s failed", user.cif_number)
                continue
            ExpiryNotification.objects.filter(pk__in=[n.pk for n in notifications]).update(emailed_at=timezone.now())
            sent += 1
        return sent
