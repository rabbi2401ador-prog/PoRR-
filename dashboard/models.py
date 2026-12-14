from django.conf import settings
from django.db import models


class ExpiryNotification(models.Model):
    class Stage(models.TextChoices):
        DAYS_30 = "DAYS_30", "Expires within 30 days"
        DAYS_7 = "DAYS_7", "Expires within 7 days"
        EXPIRED = "EXPIRED", "Expired"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expiry_notifications")
    document = models.ForeignKey("documents.Document", on_delete=models.CASCADE, related_name="expiry_notifications")
    expiry_date = models.DateField()
    stage = models.CharField(max_length=10, choices=Stage.choices, default=Stage.DAYS_30)
    emailed_at = models.DateTimeField(null=True, blank=True)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    is_dismissed = models.BooleanField(default=False)
    dismissed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One notification per user, document, expiry date and stage (30-day, 7-day, expired).
            models.UniqueConstraint(fields=["recipient", "document", "expiry_date", "stage"],
                                    name="unique_expiry_notification_per_stage")
        ]

    def __str__(self):
        return f"{self.recipient_id}: {self.document_id} expires {self.expiry_date}"
