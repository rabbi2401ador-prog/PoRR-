from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_user_division_assignment"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("UORM", "User - UORM"),
                    ("HOD", "User - HoD"),
                    ("DIVISION_HEAD", "Division Head"),
                    ("ADMIN", "Admin"),
                    ("SUPER_ADMIN", "Super Admin"),
                ],
                default="UORM",
                max_length=20,
            ),
        ),
    ]
