"""Remove a user's two-factor devices (lost or replaced phone). The user sets up again at next sign-in."""
from django.core.management.base import BaseCommand, CommandError
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import User
from audit.models import AuditEvent
from audit.services import record


class Command(BaseCommand):
    help = "Reset two-factor sign-in for a CIF (the user must set it up again at next sign-in)."

    def add_arguments(self, parser):
        parser.add_argument("cif", help="CIF number of the user")

    def handle(self, *args, cif, **options):
        user = User.objects.filter(cif_number=cif).first()
        if user is None:
            raise CommandError(f"No user with CIF {cif}.")
        removed, _ = TOTPDevice.objects.filter(user=user).delete()
        record(None, AuditEvent.Action.MFA_RESET, user, description="Reset with manage.py reset_mfa")
        self.stdout.write(self.style.SUCCESS(f"Removed {removed} device(s) for {cif}. They will set up two-factor sign-in at next sign-in."))
