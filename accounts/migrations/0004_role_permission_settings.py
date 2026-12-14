from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_alter_user_role"),
    ]

    operations = [
        migrations.CreateModel(
            name="RolePermissionSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("team_erm_global_read", models.BooleanField(default=True)),
                ("team_erm_report_download", models.BooleanField(default=True)),
                ("borg_sorg_global_read", models.BooleanField(default=False)),
                ("borg_sorg_report_download", models.BooleanField(default=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="role_permission_updates", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "Role Permission Setting", "verbose_name_plural": "Role Permission Settings"},
        ),
    ]
