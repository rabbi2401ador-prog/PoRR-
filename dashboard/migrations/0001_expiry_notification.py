from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("documents", "0003_document_attachment_encryption"),
    ]
    operations = [
        migrations.CreateModel(
            name="ExpiryNotification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("expiry_date", models.DateField()),
                ("message", models.CharField(max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("is_dismissed", models.BooleanField(default=False)),
                ("dismissed_at", models.DateTimeField(blank=True, null=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="expiry_notifications", to="documents.document")),
                ("recipient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="expiry_notifications", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="expirynotification",
            constraint=models.UniqueConstraint(fields=("recipient", "document", "expiry_date"), name="unique_expiry_notification_per_user_doc_date"),
        ),
    ]
