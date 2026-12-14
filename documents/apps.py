from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "documents"
    verbose_name = "PoRR Document Management"

    def ready(self):
        # SEC-19: PDF exports never load external resources, so ReportLab must not
        # fetch URLs or read local files referenced in markup (e.g. <img src=...>).
        from reportlab import rl_config

        rl_config.trustedHosts = []
        rl_config.trustedSchemes = ["data"]
