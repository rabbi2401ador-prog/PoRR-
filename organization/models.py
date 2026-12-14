from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError


class Company(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Companies"

    @property
    def display_name(self):
        code = (self.code or "").strip().upper()
        return f"IDLC {code}" if code else (self.name or "—")

    def __str__(self):
        return self.name


class Division(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="divisions")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_division_name_per_company"),
        ]

    def __str__(self):
        return f"{self.name} ({self.company.code})"


class Department(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="departments")
    division = models.ForeignKey(
        Division, on_delete=models.PROTECT, related_name="departments",
        null=True, blank=True
    )
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["company__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unique_department_code_per_company")
        ]

    def clean(self):
        if self.division_id and self.company_id and self.division.company_id != self.company_id:
            raise ValidationError({"division": "Division must belong to the selected company."})

    def save(self, *args, **kwargs):
        if self.division_id and self.company_id and self.division.company_id != self.company_id:
            raise ValidationError("Division must belong to the selected company.")
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        """Return the department name with its code exactly once."""
        label = (self.name or "").strip()
        suffix = f" ({self.code})"
        if label.upper().endswith(suffix.upper()):
            label = label[:-len(suffix)].rstrip()
        return f"{label} ({self.code})" if self.code else label

    def __str__(self):
        return f"{self.name} ({self.company.code})"


class OrganizationAuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="organization_audit_events")
    action = models.CharField(max_length=40)
    object_type = models.CharField(max_length=40)
    object_id = models.PositiveBigIntegerField()
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} {self.object_type} #{self.object_id}"
