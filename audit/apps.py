from django.apps import AppConfig


class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "audit"
    verbose_name = "Audit Log"

    def ready(self):
        # Register login / logout / failed-login signal handlers.
        from . import signals  # noqa: F401
