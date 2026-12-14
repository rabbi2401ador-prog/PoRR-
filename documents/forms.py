from datetime import date, timedelta
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.core.files.base import ContentFile
from organization.models import Company, Department
from porr_project.input_validation import clean_id, clean_ids
from .attachment_crypto import store_attachment
from .pdf_safety import find_active_content
from .models import Document, DocumentDepartment, DocumentAttachment

MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_DOCUMENT_UPLOAD_SIZE = 25 * 1024 * 1024
MAX_ATTACHMENTS = 2


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        cleaned = []
        errors = []
        for uploaded in files:
            try:
                cleaned.append(super().clean(uploaded, initial))
            except ValidationError as exc:
                errors.extend(exc.error_list)
        if errors:
            raise ValidationError(errors)
        return cleaned


class DocumentSubmissionForm(forms.ModelForm):
    departments = forms.ModelMultipleChoiceField(
        queryset=Department.objects.none(),
        widget=forms.SelectMultiple(attrs={"class": "form-select", "size": "6"}),
        help_text="For a Common Document, select every department that should receive it."
    )
    attachments = MultipleFileField(
        required=True,
        help_text="PDF only. Maximum 2 files; combined size must not exceed 25 MB."
    )

    class Meta:
        model = Document
        fields = [
            "company", "document_type", "name", "criteria", "departments",
            "version_number", "policy_owner", "final_approval_authority",
            "approval_date", "validity_mode", "validity_date",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"maxlength": 150, "placeholder": "Maximum 150 characters"}),
            "version_number": forms.TextInput(attrs={"maxlength": 50}),
            "policy_owner": forms.TextInput(attrs={"maxlength": 50}),
            "final_approval_authority": forms.TextInput(attrs={"maxlength": 50}),
            "approval_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "validity_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, user=None, instance=None, **kwargs):
        self.user = user
        super().__init__(*args, instance=instance, **kwargs)
        self.fields["company"].queryset = Company.objects.filter(is_active=True)
        self.fields["departments"].queryset = Department.objects.none()

        if user and user.role == "UORM":
            self.fields["company"].queryset = Company.objects.filter(pk=user.company_id)
            self.fields["company"].initial = user.company_id
            self.fields["company"].disabled = True
            self.fields["departments"].queryset = Department.objects.filter(
                company_id=user.company_id, is_active=True
            ).order_by("name")
            self.fields["departments"].initial = [user.department_id]
            self.fields["departments"].required = True
        else:
            company_id = clean_id(self.data.get("company")) or (
                instance.company_id if instance and instance.pk else None
            )
            if company_id:
                self.fields["departments"].queryset = Department.objects.filter(company_id=company_id, is_active=True)

        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["approval_date"].required = False
        self.fields["validity_date"].required = False
        self.fields["version_number"].required = False
        if instance and instance.pk:
            self.fields["attachments"].required = False

    def clean_attachments(self):
        # Validation only. Storage (and encryption at rest when a key is
        # configured) happens in documents.attachment_crypto.store_attachment.
        files = self.cleaned_data.get("attachments") or []
        # F10: on edit, attachments ticked "Remove" no longer count towards the limits.
        self.attachments_to_remove = []
        kept = []
        if self.instance and self.instance.pk:
            removed_ids = {int(pk) for pk in clean_ids(self.data.getlist("remove_attachments"))}
            for attachment in self.instance.attachments.all():
                (self.attachments_to_remove if attachment.pk in removed_ids else kept).append(attachment)
        existing = len(kept)
        if not files and not existing:
            raise ValidationError("At least one PDF attachment is mandatory.")
        if len(files) + existing > MAX_ATTACHMENTS:
            raise ValidationError("A document can have a maximum of two attachments in total. "
                                  "Tick \"Remove\" next to an existing file to replace it.")
        total = sum(a.size_bytes for a in kept)
        for uploaded in files:
            total += uploaded.size
            if uploaded.size > MAX_FILE_SIZE:
                raise ValidationError(f"{uploaded.name}: file size cannot exceed 25 MB.")
            if not uploaded.name.lower().endswith(".pdf"):
                raise ValidationError("Only PDF files are allowed.")
            head = uploaded.read(5)
            uploaded.seek(0)
            if head != b"%PDF-":
                raise ValidationError(f"{uploaded.name} is not a valid PDF file.")
            # SEC-09: reviewers open these files, so refuse PDFs with active content.
            problems = find_active_content(uploaded.read())
            uploaded.seek(0)
            if problems:
                raise ValidationError(
                    f"{uploaded.name} was rejected because it contains {', '.join(problems)}. "
                    "Please upload a plain PDF (for example, use 'Print to PDF' to create a clean copy)."
                )
        if total > MAX_DOCUMENT_UPLOAD_SIZE:
            raise ValidationError("Combined attachment size for one document cannot exceed 25 MB.")
        return files

    def clean(self):
        cleaned = super().clean()
        company = cleaned.get("company")
        departments = cleaned.get("departments")
        criteria = cleaned.get("criteria")
        validity_mode = cleaned.get("validity_mode")
        approval_date = cleaned.get("approval_date")
        validity_date = cleaned.get("validity_date")

        if self.user and self.user.role == "UORM":
            own_department = Department.objects.filter(
                pk=self.user.department_id, company_id=self.user.company_id, is_active=True
            ).first()
            if not own_department:
                # Never fall back to "any department" when the user's own unit is unusable.
                raise ValidationError(
                    "Your department is inactive or not assigned, so you cannot submit documents. "
                    "Please contact the PoRR Desk."
                )
            if criteria == Document.Criteria.ONE_OFF:
                cleaned["departments"] = Department.objects.filter(pk=own_department.pk)
                departments = cleaned["departments"]
            elif criteria == Document.Criteria.COMMON and departments is not None:
                if not departments.filter(pk=own_department.pk).exists():
                    self.add_error(
                        "departments",
                        "A Common Document you submit must include your own department "
                        f"({own_department.name}).",
                    )
        if company and departments:
            if any(d.company_id != company.id for d in departments):
                self.add_error("departments", "All selected departments must belong to the selected company.")
            if criteria == Document.Criteria.ONE_OFF and departments.count() != 1:
                self.add_error("departments", "A One-off Document must be assigned to exactly one department.")
            if criteria == Document.Criteria.COMMON and departments.count() < 2:
                self.add_error("departments", "A Common Document must be assigned to at least two departments.")

        if validity_mode == Document.ValidityMode.NA:
            cleaned["validity_date"] = None
        elif validity_mode == Document.ValidityMode.TWO_YEARS and not approval_date:
            self.add_error("approval_date", "Approval Date is required for Automatic Calculation mode.")
        elif validity_mode == Document.ValidityMode.TWO_YEARS and approval_date:
            try:
                cleaned["validity_date"] = approval_date.replace(year=approval_date.year + 2)
            except ValueError:
                cleaned["validity_date"] = approval_date.replace(year=approval_date.year + 2, day=28)
        elif validity_mode == Document.ValidityMode.MANUAL and not validity_date:
            self.add_error("validity_date", "Validity Date is required for Manual mode.")
        elif validity_mode == Document.ValidityMode.MANUAL and approval_date and validity_date and validity_date < approval_date:
            self.add_error("validity_date", "Validity date cannot be earlier than approval date.")
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        document = super().save(commit=False)
        if commit:
            document.save()
            self.save_m2m()
            DocumentDepartment.objects.filter(document=document).delete()
            for department in self.cleaned_data["departments"]:
                DocumentDepartment.objects.create(document=document, department=department)
            for uploaded in self.cleaned_data.get("attachments", []):
                # Same path as the views: encrypted at rest when a key is configured.
                store_attachment(document, uploaded)
        return document
