from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("documents", "0002_document_discontinuation")]
    operations = [
        migrations.AddField(
            model_name="documentattachment",
            name="is_encrypted",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="document",
            name="criteria",
            field=models.CharField(
                choices=[("ONE_OFF", "On-Off Document"), ("COMMON", "Common Document")],
                default="ONE_OFF", max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="document",
            name="validity_mode",
            field=models.CharField(
                choices=[
                    ("MANUAL", "Manual validity date"),
                    ("TWO_YEARS", "Automatically calculate two years"),
                    ("NA", "N/A"),
                ],
                default="MANUAL", max_length=12,
            ),
        ),
    ]
