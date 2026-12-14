from datetime import date, timedelta
from django.test import TestCase
from django.urls import reverse
from accounts.models import User
from organization.models import Company, Department, Division
from documents.models import Document


class DivisionHeadDashboardTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="DHT", name="Division Head Test Co")
        self.division = Division.objects.create(company=self.company, name="Operations Division")
        self.in_scope_department = Department.objects.create(
            company=self.company, division=self.division, code="OPS", name="Operations"
        )
        self.out_scope_department = Department.objects.create(
            company=self.company, code="LEGAL", name="Legal"
        )
        self.user = User.objects.create_user(
            cif_number="DH1001", password="Strong-DH-Password-123!",
            email="dh-test@example.invalid", first_name="Test", last_name="Division Head",
            role=User.Role.DIVISION_HEAD, division=self.division,
        )
        Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="In Scope Policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Operations", final_approval_authority="CEO",
            approval_date=date.today(), validity_date=date.today() + timedelta(days=365),
            workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.user,
        ).departments.add(self.in_scope_department)
        Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="Out of Scope Policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Legal", final_approval_authority="CEO",
            approval_date=date.today(), validity_date=date.today() + timedelta(days=365),
            workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.user,
        ).departments.add(self.out_scope_department)
        self.client.force_login(self.user)

    def test_division_head_dashboard_only_shows_current_mapped_department_documents(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "In Scope Policy")
        self.assertNotContains(response, "Out of Scope Policy")

    def test_division_head_report_is_scoped_to_current_division_mapping(self):
        # Reports now require a report type; document names appear in the
        # Details section, which also requires a status filter.
        response = self.client.get(reverse("report_download"), {"report_type": "details", "status": "VALID"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "In Scope Policy")
        self.assertNotContains(response, "Out of Scope Policy")

    def test_division_head_register_is_scoped_to_division(self):
        # Design change: BORG/SORG now has a read-only register limited to the
        # departments mapped to their division (approved documents only).
        response = self.client.get(reverse("document_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "In Scope Policy")
        self.assertNotContains(response, "Out of Scope Policy")

    def test_division_head_pdf_and_excel_exports_are_available(self):
        # Exports require a report type (report gate added after this test was written).
        pdf = self.client.get(reverse("report_download"), {"format": "pdf", "report_type": "category"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn(b"PoRR_Report.pdf", pdf["Content-Disposition"].encode())

        xlsx = self.client.get(reverse("report_download"), {"format": "xlsx", "report_type": "category"})
        self.assertEqual(xlsx.status_code, 200)
        self.assertIn("spreadsheetml", xlsx["Content-Type"])
        self.assertIn("PoRR_Report.xlsx", xlsx["Content-Disposition"])


class PercentageFormattingTests(TestCase):
    def test_zero_percentage_always_has_one_decimal_place(self):
        from dashboard.reporting import _format_percentage
        self.assertEqual(_format_percentage(0), "0.0%")
        self.assertEqual(_format_percentage(0.0), "0.0%")

    def test_non_zero_percentage_always_has_one_decimal_place(self):
        from dashboard.reporting import _format_percentage
        self.assertEqual(_format_percentage(25), "25.0%")
        self.assertEqual(_format_percentage(12.34), "12.3%")

class BorgSorgReportConsistencyTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="BSC", name="BORG/SORG Test Co")
        self.division = Division.objects.create(company=self.company, name="Test BORG/SORG")
        self.department_a = Department.objects.create(
            company=self.company, division=self.division, code="A", name="Department A"
        )
        self.department_b = Department.objects.create(
            company=self.company, division=self.division, code="B", name="Department B"
        )
        self.user = User.objects.create_user(
            cif_number="BS2001", password="Strong-BS-Password-123!",
            email="borg-sorg-test@example.invalid", first_name="Test", last_name="BORG/SORG",
            role=User.Role.DIVISION_HEAD, division=self.division,
        )
        shared_doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="Shared Mapped Policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Operations", final_approval_authority="CEO",
            approval_date=date.today(), validity_date=date.today() + timedelta(days=365),
            workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.user,
        )
        shared_doc.departments.add(self.department_a, self.department_b)
        self.client.force_login(self.user)

    def test_dashboard_counts_each_mapped_department_assignment(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"]["total"], 2)
        self.assertEqual(response.context["counts"]["valid"], 2)

    def test_borg_sorg_report_does_not_offer_overall_company_summary(self):
        response = self.client.get(reverse("report_download"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Overall Company-wise Summary")
        choices = response.context["report_type_choices"]
        self.assertNotIn("overall", [key for key, _label in choices])

    def test_legacy_overall_report_parameter_is_ignored_for_borg_sorg(self):
        response = self.client.get(reverse("report_download"), {"report_type": "overall"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["report_ready"])


class DivisionHeadApprovedOnlyTests(TestCase):
    """SEC-12: BORG/SORG (read-only) must never see pending or rejected drafts."""

    def setUp(self):
        self.company = Company.objects.create(code="DHA", name="DH Approved Co")
        self.division = Division.objects.create(company=self.company, name="Ops Division")
        self.dept = Department.objects.create(company=self.company, division=self.division, code="OPS", name="Operations")
        self.uorm = User.objects.create_user(
            cif_number="DHA001", password="Strong-Password-123!", email="dha-u@example.invalid",
            first_name="U", company=self.company, department=self.dept, role=User.Role.UORM)
        self.dh = User.objects.create_user(
            cif_number="DHA002", password="Strong-Password-123!", email="dha-dh@example.invalid",
            first_name="D", role=User.Role.DIVISION_HEAD, division=self.division)
        for name, status in [("Approved Visible Policy", Document.WorkflowStatus.APPROVED),
                             ("Pending Draft Policy", Document.WorkflowStatus.PENDING),
                             ("Rejected Draft Policy", Document.WorkflowStatus.REJECTED)]:
            Document.objects.create(
                company=self.company, document_type=Document.DocumentType.CORE_POLICY, name=name,
                criteria=Document.Criteria.ONE_OFF, policy_owner="Ops", final_approval_authority="CEO",
                validity_mode=Document.ValidityMode.NA, workflow_status=status, submitted_by=self.uorm,
            ).departments.add(self.dept)
        self.client.force_login(self.dh)

    def test_register_shows_only_approved(self):
        r = self.client.get(reverse("document_list"))
        self.assertContains(r, "Approved Visible Policy")
        self.assertNotContains(r, "Pending Draft Policy")
        self.assertNotContains(r, "Rejected Draft Policy")

    def test_dashboard_shows_only_approved(self):
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "Approved Visible Policy")
        self.assertNotContains(r, "Pending Draft Policy")
        self.assertNotContains(r, "Rejected Draft Policy")
        self.assertEqual(r.context["counts"]["total"], 1)


class MalformedQueryParameterTests(TestCase):
    """SEC-15: malformed IDs/dates in URLs must never cause HTTP 500."""

    BAD_IDS = ["abc", "²", "-1", "1.5", "0", "99999999999999999999", "1;DROP"]

    def setUp(self):
        self.company = Company.objects.create(code="MQP", name="Malformed Param Co")
        self.division = Division.objects.create(company=self.company, name="MQP Division")
        self.dept = Department.objects.create(company=self.company, division=self.division, code="D1", name="Dept 1")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid",
            first_name=cif, role=role, **kw)
        self.users = {
            "ADMIN": mk("MQP01", User.Role.ADMIN),
            "UORM": mk("MQP02", User.Role.UORM, company=self.company, department=self.dept),
            "HOD": mk("MQP03", User.Role.HOD, company=self.company, department=self.dept),
            "DIVISION_HEAD": mk("MQP04", User.Role.DIVISION_HEAD, division=self.division),
        }

    def _urls(self, bad):
        return [
            f"/dashboard/?company={bad}",
            f"/users/?company={bad}",
            f"/users/departments/?company_id={bad}",
            f"/documents/?company={bad}&department={bad}",
            f"/documents/export/excel/?company={bad}&department={bad}",
            f"/reports/?report_type=category&company={bad}&department={bad}",
            f"/documents/unique/?company={bad}",
            f"/organization/divisions/new/?company={bad}",
        ]

    def test_bad_ids_never_cause_server_error(self):
        for role, user in self.users.items():
            self.client.force_login(user)
            for bad in self.BAD_IDS:
                for url in self._urls(bad):
                    with self.subTest(role=role, url=url):
                        self.assertLess(self.client.get(url).status_code, 500)

    def test_impossible_dates_never_cause_server_error(self):
        self.client.force_login(self.users["ADMIN"])
        for value in ["2025-02-30", "2025-13-01", "abc", "9999-99-99"]:
            url = f"/reports/?report_type=category&company={self.company.pk}&from_date={value}&to_date={value}"
            with self.subTest(value=value):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_helpers(self):
        from porr_project.input_validation import clean_id, clean_ids, clean_date
        self.assertEqual(clean_id("0012"), "12")
        self.assertEqual(clean_id("²"), "")
        self.assertEqual(clean_id("-3"), "")
        self.assertEqual(clean_id("0"), "")
        self.assertEqual(clean_ids(["1", "x", "2"]), ["1", "2"])
        self.assertIsNone(clean_date("2025-02-30"))
        self.assertEqual(str(clean_date("2025-02-28")), "2025-02-28")


class ExcelFormulaInjectionTests(TestCase):
    """SEC-06: user-entered text must never be exported as a live Excel formula."""

    PAYLOAD = '=HYPERLINK("http://example.invalid/x","Click")'

    def setUp(self):
        self.company = Company.objects.create(code="XLS", name="Excel Safety Co")
        self.dept = Department.objects.create(company=self.company, code="D1", name="Dept 1")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid",
            first_name=cif, role=role, **kw)
        self.admin = mk("XLS01", User.Role.ADMIN)
        self.hod = mk("XLS02", User.Role.HOD, company=self.company, department=self.dept)
        Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY, name=self.PAYLOAD,
            version_number="=1+1", criteria=Document.Criteria.ONE_OFF, policy_owner="@SUM(A1)",
            final_approval_authority="Board", approval_date=date.today(),
            validity_date=date.today() + timedelta(days=30),
            workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.admin,
        ).departments.add(self.dept)

    def _assert_no_formulas(self, response):
        from io import BytesIO
        from openpyxl import load_workbook
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        wb = load_workbook(BytesIO(response.content))
        cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row]
        self.assertFalse([c.coordinate for c in cells if c.data_type == "f"], "live formula cells found")
        self.assertIn(self.PAYLOAD, [c.value for c in cells], "payload text should still be shown as text")

    def test_team_erm_register_excel(self):
        self.client.force_login(self.hod)
        self._assert_no_formulas(self.client.get("/documents/export/excel/"))

    def test_report_excel(self):
        self.client.force_login(self.admin)
        url = (f"/reports/?report_type=overall&report_type=category&report_type=details"
               f"&status=VALID&status=EXPIRED&status=NA&company={self.company.pk}&format=xlsx")
        self._assert_no_formulas(self.client.get(url))

    def test_unique_document_list_excel(self):
        self.client.force_login(self.admin)
        self._assert_no_formulas(self.client.get("/documents/unique/?format=xlsx"))


class QueryCountDoesNotGrowWithDocumentsTests(TestCase):
    """O2: report/dashboard pages must not run one SQL query per document (N+1)."""

    def setUp(self):
        self.company = Company.objects.create(code="NPO", name="N plus one Co")
        self.division = Division.objects.create(company=self.company, name="NPO Division")
        self.depts = [Department.objects.create(company=self.company, division=self.division, code=f"D{i}", name=f"Dept {i}")
                      for i in range(3)]
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid",
            first_name=cif, role=role, **kw)
        self.admin = mk("NPO01", User.Role.ADMIN)
        self.dh = mk("NPO02", User.Role.DIVISION_HEAD, division=self.division)
        self.made = 0

    def _add_documents(self, n):
        for _ in range(n):
            self.made += 1
            doc = Document.objects.create(
                company=self.company, document_type=Document.DocumentType.CORE_POLICY, name=f"Doc {self.made:03d}",
                criteria=Document.Criteria.COMMON, policy_owner="O", final_approval_authority="B",
                approval_date=date.today(), validity_date=date.today() + timedelta(days=100),
                workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.admin)
            doc.departments.add(*self.depts[:2])

    def _queries(self, user, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_login(user)
        with CaptureQueriesContext(connection) as q:
            self.assertEqual(self.client.get(url).status_code, 200)
        return len(q.captured_queries)

    def test_query_counts_are_constant(self):
        st = "&status=VALID&status=EXPIRED&status=NA"
        pages = [
            (self.admin, "/documents/unique/"),
            (self.admin, f"/reports/?report_type=category&report_type=unit&report_type=details{st}&company={self.company.pk}"
                         + "".join(f"&department={d.pk}" for d in self.depts)),
            (self.dh, "/dashboard/"),
            (self.dh, f"/reports/?report_type=category&report_type=unit&report_type=details{st}"),
        ]
        self._add_documents(3)
        for u, url in pages:  # warm-up: first request creates one-off rows (settings, session)
            self._queries(u, url)
        small = [self._queries(u, url) for u, url in pages]
        self._add_documents(27)
        large = [self._queries(u, url) for u, url in pages]
        for (user, url), s, l in zip(pages, small, large):
            with self.subTest(url=url):
                self.assertEqual(s, l, f"{url}: {s} queries with 3 docs but {l} with 30 docs")


from django.test import override_settings as _override_settings


class ExportLimitTests(TestCase):
    """SEC-11: oversized or too-frequent exports are refused with a helpful message."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.company = Company.objects.create(code="EXL", name="Export Limit Co")
        self.dept = Department.objects.create(company=self.company, code="E1", name="Exp Dept")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid",
            first_name=cif, role=role, **kw)
        self.admin = mk("EXL01", User.Role.ADMIN)
        self.hod = mk("EXL02", User.Role.HOD, company=self.company, department=self.dept)
        for i in range(12):
            Document.objects.create(
                company=self.company, document_type=Document.DocumentType.CORE_POLICY, name=f"Doc {i:02d}",
                criteria=Document.Criteria.ONE_OFF, policy_owner="O", final_approval_authority="B",
                approval_date=date.today(), validity_date=date.today() + timedelta(days=30),
                workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.admin,
            ).departments.add(self.dept)
        self.report = (f"/reports/?report_type=overall&report_type=category&report_type=details"
                       f"&status=VALID&status=EXPIRED&status=NA&company={self.company.pk}")

    @_override_settings(PORR_EXPORT_MAX_ROWS={"xlsx": 10, "pdf": 10, "png": 10})
    def test_exports_over_row_limit_are_refused_everywhere(self):
        self.client.force_login(self.admin)
        for url in [self.report + "&format=pdf", self.report + "&format=png", self.report + "&format=xlsx",
                    "/documents/unique/?format=xlsx", "/documents/unique/?format=png"]:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 302)
                self.assertNotIn("format=", r["Location"])
        r = self.client.get(self.report + "&format=pdf", follow=True)
        self.assertContains(r, "above the limit of 10")
        self.client.force_login(self.hod)
        r = self.client.get("/documents/export/excel/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/documents/"))

    def test_exports_under_limit_still_work(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.report + "&format=pdf")["Content-Type"], "application/pdf")

    @_override_settings(PORR_EXPORTS_PER_MINUTE=3)
    def test_export_rate_limit(self):
        self.client.force_login(self.admin)
        statuses = [self.client.get("/documents/unique/?format=xlsx").status_code for _ in range(5)]
        self.assertEqual(statuses, [200, 200, 200, 302, 302])


class SqlCountingMatchesPythonTests(TestCase):
    """O1: SQL aggregation must give exactly the numbers of the original Python counting."""

    def setUp(self):
        self.company = Company.objects.create(code="SQL", name="SQL Count Co")
        self.depts = [Department.objects.create(company=self.company, code=f"Q{i}", name=f"Q {i}") for i in range(3)]
        Department.objects.filter(pk=self.depts[2].pk).update(is_active=False)
        self.user = User.objects.create_user(cif_number="SQL01", password="Strong-Password-123!",
                                             email="sql@example.invalid", first_name="S", role=User.Role.ADMIN)
        today = date.today()
        specs = [  # (status, mode, validity_date, departments)
            ("APPROVED", "MANUAL", today + timedelta(days=5), [0, 1]),
            ("APPROVED", "MANUAL", today - timedelta(days=5), [0]),
            ("APPROVED", "MANUAL", today, [1, 2]),          # expiry day itself counts as VALID
            ("APPROVED", "MANUAL", None, [0]),               # NOT_SET
            ("APPROVED", "NA", None, [0, 1, 2]),
            ("APPROVED", "MANUAL", today + timedelta(days=1), []),  # unassigned: counts once
            ("PENDING", "MANUAL", today + timedelta(days=9), [0]),  # total only
            ("REJECTED", "NA", None, []),                            # unassigned, total only
        ]
        for i, (status, mode, vdate, dept_idx) in enumerate(specs):
            doc = Document.objects.create(
                company=self.company, document_type=[t for t, _ in Document.DocumentType.choices][i % 3],
                name=f"Doc {i}", criteria="ONE_OFF", policy_owner="O", final_approval_authority="B",
                validity_mode=mode, validity_date=vdate, workflow_status=status, submitted_by=self.user)
            doc.departments.add(*[self.depts[j] for j in dept_idx])

    def test_assignment_counts_match(self):
        from dashboard.views import _assignment_status_counts, _assignment_status_counts_in_python
        qs = Document.objects.filter(company=self.company, is_deleted=False, is_discontinued=False)
        python = _assignment_status_counts_in_python(list(qs.prefetch_related("departments")))
        self.assertEqual(_assignment_status_counts(qs), python)
        ids = [self.depts[0].pk, self.depts[2].pk]
        self.assertEqual(_assignment_status_counts(qs, department_ids=ids),
                         _assignment_status_counts_in_python(list(qs.prefetch_related("departments")), ids))

    def test_category_counts_match_python(self):
        from dashboard.views import _assignment_category_summary, _assignment_status_counts_in_python
        qs = Document.objects.filter(company=self.company, is_deleted=False, is_discontinued=False)
        sql_rows = {row["key"]: row for row in _assignment_category_summary(qs)}
        for key, _ in Document.DocumentType.choices:
            docs = list(qs.filter(document_type=key).prefetch_related("departments"))
            expected = _assignment_status_counts_in_python(docs)
            with self.subTest(type=key):
                self.assertEqual({k: sql_rows[key][k] for k in expected}, expected)

    def test_expected_totals(self):
        from dashboard.views import _assignment_status_counts
        qs = Document.objects.filter(company=self.company)
        # assignments: 2+1+2+1+3+0+1+0 = 10, plus 2 unassigned documents counted once = 12
        self.assertEqual(_assignment_status_counts(qs),
                         {"total": 12, "valid": 4 + 1, "expired": 1, "not_set": 1, "na": 3})


class ExpiryNotificationCommandTests(TestCase):
    """F4: windowed stages, catch-up, idempotency, recipients and optional email."""

    def setUp(self):
        from django.utils import timezone as tz
        self.today = tz.localdate()
        self.company = Company.objects.create(code="NOT", name="Notify Co")
        self.division = Division.objects.create(company=self.company, name="Notify Division")
        self.dept = Department.objects.create(company=self.company, division=self.division, code="N1", name="Notify Dept")
        self.other_dept = Department.objects.create(company=self.company, code="N2", name="Other Dept")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid", first_name=cif, role=role, **kw)
        self.uorm = mk("NOT01", User.Role.UORM, company=self.company, department=self.dept)
        self.other_uorm = mk("NOT02", User.Role.UORM, company=self.company, department=self.other_dept)
        self.dh = mk("NOT03", User.Role.DIVISION_HEAD, division=self.division)

    def _doc(self, days, **kw):
        doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY, name=f"Doc {days}",
            criteria=Document.Criteria.ONE_OFF, policy_owner="O", final_approval_authority="B",
            validity_date=self.today + timedelta(days=days), workflow_status=Document.WorkflowStatus.APPROVED,
            submitted_by=self.uorm, **kw)
        doc.departments.add(self.dept)
        return doc

    def _run(self):
        import io
        from django.core.management import call_command
        call_command("send_expiry_notifications", stdout=io.StringIO())

    def _stages(self, user):
        from dashboard.models import ExpiryNotification
        return sorted((n.document.name, n.stage) for n in ExpiryNotification.objects.filter(recipient=user))

    def test_stages_by_window(self):
        for days in (45, 30, 20, 8, 7, 0, -1, -30, -31):
            self._doc(days)
        self._run()
        self.assertEqual(self._stages(self.uorm), sorted([
            ("Doc 30", "DAYS_30"), ("Doc 20", "DAYS_30"), ("Doc 8", "DAYS_30"),
            ("Doc 7", "DAYS_7"), ("Doc 0", "DAYS_7"),
            ("Doc -1", "EXPIRED"), ("Doc -30", "EXPIRED"),
        ]))

    def test_recipients_include_division_head_but_not_other_departments(self):
        self._doc(10)
        self._run()
        self.assertEqual(len(self._stages(self.uorm)), 1)
        self.assertEqual(len(self._stages(self.dh)), 1)
        self.assertEqual(self._stages(self.other_uorm), [])

    def test_rerun_is_idempotent_and_next_stage_follows(self):
        from dashboard.models import ExpiryNotification
        doc = self._doc(10)
        self._run(); self._run()
        self.assertEqual(ExpiryNotification.objects.filter(recipient=self.uorm).count(), 1)
        Document.objects.filter(pk=doc.pk).update(validity_date=self.today + timedelta(days=5))  # time passes
        self._run()
        self.assertEqual([s for _, s in self._stages(self.uorm)], ["DAYS_30", "DAYS_7"])

    def test_na_discontinued_and_pending_are_skipped(self):
        self._doc(10, validity_mode=Document.ValidityMode.NA)
        self._doc(11, is_discontinued=True)
        Document.objects.filter(pk=self._doc(12).pk).update(workflow_status=Document.WorkflowStatus.PENDING)
        self._run()
        self.assertEqual(self._stages(self.uorm), [])

    @_override_settings(PORR_SEND_EMAIL=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                        PORR_SITE_URL="https://porr.example.invalid")
    def test_one_summary_email_per_recipient(self):
        from django.core import mail
        from dashboard.models import ExpiryNotification
        self._doc(10); self._doc(3)
        self._run()
        to = sorted(m.to[0] for m in mail.outbox)
        self.assertEqual(to, ["NOT01@example.invalid", "NOT03@example.invalid"])
        self.assertIn("Doc 10", mail.outbox[0].body)
        self.assertIn("https://porr.example.invalid/dashboard/", mail.outbox[0].body)
        self.assertFalse(ExpiryNotification.objects.filter(emailed_at__isnull=True).exists())
        self._run()
        self.assertEqual(len(mail.outbox), 2)  # nothing new -> no new email

    def test_no_email_without_smtp(self):
        from django.core import mail
        self._doc(10)
        self._run()
        self.assertEqual(len(mail.outbox), 0)
