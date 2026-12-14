from django.core.exceptions import ValidationError
from django.test import TestCase
from .models import Company, Department, Division
from .forms import DivisionForm
from django.forms import CheckboxSelectMultiple


class DivisionMappingTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="DCO1", name="Division Mapping Co")
        self.other_company = Company.objects.create(code="DCO2", name="Other Co")
        self.division = Division.objects.create(company=self.company, name="Operations")
        self.department = Department.objects.create(company=self.company, code="OPS", name="Operations", division=self.division)

    def test_department_is_mapped_to_division(self):
        self.assertEqual(self.department.division, self.division)

    def test_department_cannot_be_mapped_to_another_company_division(self):
        other_division = Division.objects.create(company=self.other_company, name="Other Division")
        department = Department(company=self.company, code="RISK", name="Risk", division=other_division)
        with self.assertRaises(ValidationError):
            department.save()


class DivisionFormChecklistTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="CHK1", name="Checklist Co")
        self.dept_a = Department.objects.create(company=self.company, code="ADM", name="Administration")
        self.dept_b = Department.objects.create(company=self.company, code="FIN", name="Finance")
        self.division = Division.objects.create(company=self.company, name="Corporate")

    def test_department_widget_is_checkbox_list(self):
        form = DivisionForm(instance=self.division, initial={"company": self.company.pk})
        self.assertIsInstance(form.fields["departments"].widget, CheckboxSelectMultiple)

    def test_saving_selected_departments_updates_current_mapping(self):
        form = DivisionForm(
            data={"company": self.company.pk, "name": "Corporate", "code": "CORP",
                  "is_active": "on", "departments": [str(self.dept_a.pk), str(self.dept_b.pk)]},
            instance=self.division,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertEqual(set(self.division.departments.values_list("pk", flat=True)), {self.dept_a.pk, self.dept_b.pk})

    def test_unchecking_department_removes_it_from_current_mapping(self):
        self.dept_a.division = self.division
        self.dept_a.save()
        self.dept_b.division = self.division
        self.dept_b.save()
        form = DivisionForm(
            data={"company": self.company.pk, "name": "Corporate", "code": "CORP",
                  "is_active": "on", "departments": [str(self.dept_a.pk)]},
            instance=self.division,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.dept_a.refresh_from_db(); self.dept_b.refresh_from_db()
        self.assertEqual(self.dept_a.division_id, self.division.pk)
        self.assertIsNone(self.dept_b.division_id)


class CompanyDisplayNameTests(TestCase):
    def test_company_display_name_uses_idlc_prefix_and_code(self):
        company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.assertEqual(company.display_name, "IDLC FPLC")
