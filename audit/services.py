"""Helpers for writing audit events from views, forms and signals."""
import logging
from datetime import date, datetime
from decimal import Decimal

from django.db import transaction

from .models import AuditEvent

logger = logging.getLogger("porr.audit")


def client_ip(request):
    """Client IP as seen by Django. Behind a reverse proxy, configure the proxy
    to set REMOTE_ADDR (or extend this to trust X-Forwarded-For from it only)."""
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR") or None


def _jsonable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return value


def record(request, action, obj=None, *, description="", changes=None, actor=None,
           object_type=None, object_id=None, object_repr=None):
    """
    Write one append-only audit event. Never raises into the caller: a failure to
    audit is logged loudly but must not break the user's action.
    """
    user = actor if actor is not None else getattr(request, "user", None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    try:
        # Own savepoint: a failed audit write must not poison the caller's transaction.
        with transaction.atomic():
            return AuditEvent.objects.create(
                actor=user,
                actor_cif=getattr(user, "cif_number", "") or "",
                actor_role=getattr(user, "role", "") or "",
                action=action,
                object_type=object_type or (obj._meta.object_name if obj is not None else ""),
                object_id=str(object_id if object_id is not None else (obj.pk if obj is not None else "")),
                object_repr=(object_repr if object_repr is not None else (str(obj) if obj is not None else ""))[:255],
                description=description,
                changes={k: _jsonable(v) for k, v in (changes or {}).items()},
                ip_address=client_ip(request),
                user_agent=(request.META.get("HTTP_USER_AGENT", "") if request is not None else "")[:255],
            )
    except Exception:  # pragma: no cover - defensive; surfaced in logs
        logger.exception("AUDIT WRITE FAILED action=%s object=%s", action, object_id)
        return None


def snapshot(instance, fields):
    """Capture current values of ``fields`` (use 'departments' for the M2M)."""
    data = {}
    for field in fields:
        if field == "departments":
            data[field] = sorted(instance.departments.values_list("pk", flat=True)) if instance.pk else []
        else:
            data[field] = _jsonable(getattr(instance, field))
    return data


def diff(before, after):
    """{"field": {"before": x, "after": y}} for fields whose value changed."""
    return {
        field: {"before": before.get(field), "after": after.get(field)}
        for field in after
        if before.get(field) != after.get(field)
    }
