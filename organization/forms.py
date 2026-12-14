from django import forms
from django.db.models import Q
from porr_project.input_validation import clean_id
from .models import Company, Department, Division


class DivisionForm(forms.ModelForm):
    departments = forms.ModelMultipleChoiceField(
        queryset=Department.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"})
    )

    class Meta:
        model = Division
        fields = ["company", "name", "code", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        company_id = (
            clean_id(self.data.get("company"))
            or clean_id(self.initial.get("company"))
            or getattr(self.instance, "company_id", None)
        )
        if self.instance and self.instance.pk and not self.is_bound:
            self.fields["departments"].initial = self.instance.departments.filter(is_active=True).values_list("pk", flat=True)
        if company_id:
            available = Department.objects.filter(
                company_id=company_id, is_active=True
            ).filter(Q(division__isnull=True) | Q(division=self.instance if self.instance.pk else None))
            self.fields["departments"].queryset = available.order_by("name")

    def clean(self):
        cleaned = super().clean()
        company = cleaned.get("company")
        departments = cleaned.get("departments")
        if company and departments:
            invalid = [d.name for d in departments if d.company_id != company.id]
            if invalid:
                self.add_error("departments", "All selected Departments must belong to the selected Company.")
            already_mapped = Department.objects.filter(
                pk__in=[d.pk for d in departments], division__isnull=False
            )
            if self.instance.pk:
                already_mapped = already_mapped.exclude(division=self.instance)
            if already_mapped.exists():
                self.add_error("departments", "One or more Departments are already mapped to another Division. Remove them from the previous Division first.")
        return cleaned

    def save(self, commit=True):
        division = super().save(commit=commit)
        selected = self.cleaned_data.get("departments")
        if commit:
            # Current mapping only: replace the Division's department set.
            Department.objects.filter(division=division).exclude(pk__in=selected.values_list("pk", flat=True)).update(division=None)
            selected.update(division=division)
        return division
