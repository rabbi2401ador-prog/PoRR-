from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from organization.models import Company, Department, Division
from .models import User


class CIFLoginForm(forms.Form):
    cif_number = forms.CharField(max_length=20, label="Employee CIF Number")
    password = forms.CharField(widget=forms.PasswordInput, label="Password")

    def __init__(self, *args, request=None, **kwargs):
        self.user = None
        # The request is required so django-axes can count failed attempts
        # per CIF number and IP address.
        self.request = request
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        cif = cleaned.get("cif_number")
        password = cleaned.get("password")
        if cif and password:
            self.user = authenticate(self.request, cif_number=cif.strip(), password=password)
            if self.user is None:
                raise forms.ValidationError("Invalid CIF Number or Password.")
            if not self.user.is_active:
                raise forms.ValidationError("This account is inactive. Contact the Administrator.")
        return cleaned


class UserCreateForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput, min_length=12)
    password_confirm = forms.CharField(widget=forms.PasswordInput, label="Confirm Password")

    class Meta:
        model = User
        fields = [
            "first_name", "last_name", "cif_number", "email",
            "company", "department", "role"
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.none()
        company_id = self.data.get("company") or getattr(self.instance, "company_id", None)
        if company_id:
            self.fields["department"].queryset = Department.objects.filter(
                company_id=company_id, is_active=True
            ).order_by("name")

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        if password and cleaned.get("password_confirm") and password != cleaned.get("password_confirm"):
            self.add_error("password_confirm", "Passwords do not match.")
        if password:
            candidate = User(
                cif_number=(cleaned.get("cif_number") or "").strip(),
                email=cleaned.get("email") or "",
                first_name=cleaned.get("first_name") or "",
                last_name=cleaned.get("last_name") or "",
            )
            try:
                validate_password(password, user=candidate)
            except forms.ValidationError as exc:
                self.add_error("password", exc)

        cif = cleaned.get("cif_number")
        if cif:
            cleaned["cif_number"] = cif.strip()

        role = cleaned.get("role")
        company = cleaned.get("company")
        department = cleaned.get("department")

        if role in [User.Role.UORM, User.Role.HOD] and (not company or not department):
            raise forms.ValidationError("UORM and HoD users must be assigned to a company and department.")

        if role == User.Role.DIVISION_HEAD:
            if not company:
                self.add_error("company", "Select the Company for this Division Head.")
            # Division assignment is deliberately handled separately from registration.
            cleaned["department"] = None
        elif company and department and department.company_id != company.id:
            self.add_error("department", "Select a department belonging to the selected company.")

        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        user.is_active = True
        # The administrator knows this password, so the user must change it at first sign-in.
        user.must_change_password = True
        if user.role == User.Role.DIVISION_HEAD:
            user.division = None
            user.department = None
        if commit:
            user.save()
        return user


class DivisionAssignmentForm(forms.Form):
    division = forms.ModelChoiceField(
        queryset=Division.objects.none(),
        required=True,
        label="Assigned Division",
        empty_label="Select a Division",
    )

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Division.objects.filter(is_active=True).select_related("company").order_by("company__name", "name")
        if company:
            qs = qs.filter(company=company)
        self.fields["division"].queryset = qs
        self.fields["division"].label_from_instance = lambda obj: f"{obj.company.name} — {obj.name}"
