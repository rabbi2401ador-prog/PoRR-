"""Record sign-in, sign-out and failed sign-in attempts."""
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditEvent
from .services import record


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    record(request, AuditEvent.Action.LOGIN_SUCCESS, user, actor=user)


@receiver(user_logged_out)
def _on_logout(sender, request, user, **kwargs):
    if user is not None:
        record(request, AuditEvent.Action.LOGOUT, user, actor=user)


@receiver(user_login_failed)
def _on_login_failed(sender, credentials, request=None, **kwargs):
    # Record which CIF was attempted (never the password). Django already
    # masks password-like keys in ``credentials``.
    attempted = str((credentials or {}).get("cif_number", ""))[:20]
    record(
        request, AuditEvent.Action.LOGIN_FAILED,
        object_type="User", object_id=attempted, object_repr=f"CIF {attempted}",
        description="Failed sign-in attempt",
    )
