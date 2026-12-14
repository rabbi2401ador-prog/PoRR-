import os
import uuid
from datetime import date
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from organization.models import Company, Department


class Document(models.Model):
    class DocumentType(models.TextChoices):
        CORE_POLICY = "CORE_POLICY", "Core Policy"
        CORE_PPG = "CORE_PPG", "Core PPG"
        OTHER_POLICY = "OTHER_POLICY", "Other Policy"
        CRITICAL_MEMO = "CRITICAL_MEMO", "Critical Memo"
        SLA = "SLA", "SLA"
        DOA_DLA = "DOA_DLA", "DOA/DLA"
        REGULATORY_MOU = "REGULATORY_MOU", "Regulatory Agreement/MOU"

    class Criteria(models.TextChoices):
        ONE_OFF = "ONE_OFF", "One-off Document"
        COMMON = "COMMON", "Common Document"

    class WorkflowStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    class ValidityMode(models.TextChoices):
        MANUAL = "MANUAL", "Manual validity date"
        TWO_YEARS = "TWO_YEARS", "Automatically calculate two years"
        NA = "NA", "N/A"

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="porr_documents")
    departments = models.ManyToManyField(Department, through="DocumentDepartment", related_name="porr_documents")
    document_type = models.CharField(max_length=30, choices=DocumentType.choices)
    name = models.CharField(max_length=150)
    criteria = models.CharField(max_length=10, choices=Criteria.choices, default=Criteria.ONE_OFF)
    version_number = models.CharField(max_length=50, blank=True)
    policy_owner = models.CharField(max_length=50)
    final_approval_authority = models.CharField(max_length=50)
    approval_date = models.DateField(null=True, blank=True)
    validity_mode = models.CharField(max_length=12, choices=ValidityMode.choices, default=ValidityMode.MANUAL)
    validity_date = models.DateField(null=True, blank=True)
    workflow_status = models.CharField(max_length=10, choices=WorkflowStatus.choices, default=WorkflowStatus.PENDING)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submitted_documents")
    submitted_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_documents")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    is_discontinued = models.BooleanField(default=False)
    discontinued_at = models.DateTimeField(null=True, blank=True)
    discontinued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name="discontinued_documents"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [
            models.Index(fields=["company", "workflow_status"]),
            models.Index(fields=["workflow_status", "is_deleted"]),
            models.Index(fields=["validity_date"]),
            # O9: register / dashboard / report filters
            models.Index(fields=["is_deleted", "is_discontinued", "workflow_status", "company"], name="doc_register_scope_idx"),
            models.Index(fields=["document_type"], name="doc_type_idx"),
            models.Index(fields=["approval_date"], name="doc_approval_date_idx"),
        ]

    def __str__(self):
        return self.name

    @property
    def validity_status(self):
        if self.workflow_status != self.WorkflowStatus.APPROVED:
            return self.workflow_status
        if self.validity_mode == self.ValidityMode.NA:
            return "NA"
        if not self.validity_date:
            return "NOT_SET"
        return "EXPIRED" if self.validity_date < timezone.localdate() else "VALID"

    def clean(self):
        if self.approval_date and self.validity_date and self.validity_date < self.approval_date:
            raise ValidationError({"validity_date": "Validity date cannot be earlier than approval date."})


class DocumentDepartment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document", "department"], name="unique_document_department")
        ]

    def clean(self):
        if self.document_id and self.department_id:
            if self.document.company_id != self.department.company_id:
                raise ValidationError("A document can only be assigned to departments within its selected company.")


def document_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower() or ".pdf"
    return f"porr/{instance.document_id}/{uuid.uuid4().hex}{ext}"


class DocumentAttachment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=document_upload_path)
    is_encrypted = models.BooleanField(default=False)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at"]

    def __str__(self):
        return self.original_name
