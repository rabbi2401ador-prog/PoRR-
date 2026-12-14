"""Append-only audit trail for security- and compliance-relevant actions (SEC-05)."""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models


class AuditEvent(models.Model):
    class Action(models.TextChoices):
        # Authentication
        LOGIN_SUCCESS = "LOGIN_SUCCESS", "Sign-in"
        LOGIN_FAILED = "LOGIN_FAILED", "Failed sign-in"
        LOGOUT = "LOGOUT", "Sign-out"
        PASSWORD_CHANGE = "PASSWORD_CHANGE", "Password changed"
        # Users and permissions
        USER_CREATE = "USER_CREATE", "User created"
        USER_ACTIVATE = "USER_ACTIVATE", "User activated"
        USER_DEACTIVATE = "USER_DEACTIVATE", "User deactivated"
        DIVISION_ASSIGN = "DIVISION_ASSIGN", "BORG/SORG division assigned"
        PERMISSIONS_CHANGE = "PERMISSIONS_CHANGE", "Role permissions changed"
        # Organisation
        DIVISION_CREATE = "DIVISION_CREATE", "Division created"
        DIVISION_UPDATE = "DIVISION_UPDATE", "Division updated"
        DIVISION_STATUS = "DIVISION_STATUS", "Division activated/deactivated"
        # Documents
        DOCUMENT_CREATE = "DOCUMENT_CREATE", "Document created"
        DOCUMENT_EDIT = "DOCUMENT_EDIT", "Document edited"
        DOCUMENT_APPROVE = "DOCUMENT_APPROVE", "Document approved"
        DOCUMENT_REJECT = "DOCUMENT_REJECT", "Document rejected"
        DOCUMENT_DISCONTINUE = "DOCUMENT_DISCONTINUE", "Document discontinued"
        DOCUMENT_REINSTATE = "DOCUMENT_REINSTATE", "Document reinstated"
        ATTACHMENT_UPLOAD = "ATTACHMENT_UPLOAD", "Attachment uploaded"
        ATTACHMENT_DOWNLOAD = "ATTACHMENT_DOWNLOAD", "Attachment downloaded"
        ATTACHMENT_VIEW = "ATTACHMENT_VIEW", "Attachment viewed in browser"
        ATTACHMENT_REMOVE = "ATTACHMENT_REMOVE", "Attachment removed"
        # Two-factor sign-in
        MFA_ENROLLED = "MFA_ENROLLED", "Two-factor sign-in set up"
        MFA_VERIFIED = "MFA_VERIFIED", "Two-factor code accepted"
        MFA_FAILED = "MFA_FAILED", "Two-factor code rejected"
        MFA_RESET = "MFA_RESET", "Two-factor sign-in reset"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # The actor's CIF and role are copied at the time of the event, so the record
    # stays meaningful even if the account is later changed or removed.
    # PROTECT: a user with audit history cannot be hard-deleted (deactivate instead);
    # the database triggers below would refuse the SET NULL update anyway.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="audit_events",
    )
    actor_cif = models.CharField(max_length=20, blank=True)
    actor_role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=30, choices=Action.choices, db_index=True)
    object_type = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=40, blank=True, db_index=True)
    object_repr = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    # {"field": {"before": ..., "after": ...}} for edits; free-form details otherwise.
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["object_type", "object_id"])]
        verbose_name = "Audit event"
        verbose_name_plural = "Audit events"

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor_cif or '-'} {self.action} {self.object_type} {self.object_id}"

    def save(self, *args, **kwargs):
        # Append-only: an audit record can be written once and never modified.
        if self.pk is not None:
            raise PermissionDenied("Audit events cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Audit events cannot be deleted.")
