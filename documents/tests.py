import io
from datetime import date
from django.utils import timezone
from django.test import TestCase
from porr_project.testing import make_pdf_bytes, pdf_upload
from organization.models import Company, Department
from accounts.models import User
from .models import Document


class DocumentWorkflowTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.dept = Department.objects.create(company=self.company, code="ERM", name="ERM")
        self.user = User.objects.create_user(
            cif_number="123456", password="Test-Password-123!",
            email="user@example.invalid", first_name="Test",
            company=self.company, department=self.dept, role=User.Role.UORM
        )

    def test_approved_document_without_validity_is_not_marked_valid(self):
        doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="Test Policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Owner", final_approval_authority="Board",
            workflow_status=Document.WorkflowStatus.APPROVED,
            submitted_by=self.user
        )
        self.assertEqual(doc.validity_status, "NOT_SET")

    def test_pending_document_is_not_marked_valid(self):
        doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="Pending Policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Owner", final_approval_authority="Board",
            workflow_status=Document.WorkflowStatus.PENDING,
            submitted_by=self.user
        )
        self.assertEqual(doc.validity_status, "PENDING")


class DocumentNAValidityTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="NACO", name="N/A Test Company")
        self.department = Department.objects.create(company=self.company, code="POL", name="Policy")
        self.user = User.objects.create_user(
            cif_number="NA1001", password="Strong-NA-Password-123!",
            email="na-test@example.invalid", first_name="N/A",
            company=self.company, department=self.department, role=User.Role.UORM
        )

    def test_approved_document_with_na_validity_mode_has_na_status(self):
        document = Document.objects.create(
            company=self.company,
            document_type=Document.DocumentType.CORE_POLICY,
            name="No Expiry Policy",
            criteria=Document.Criteria.ONE_OFF,
            policy_owner="Policy",
            final_approval_authority="Board",
            approval_date=date.today(),
            validity_mode=Document.ValidityMode.NA,
            validity_date=None,
            workflow_status=Document.WorkflowStatus.APPROVED,
            submitted_by=self.user,
        )
        self.assertEqual(document.validity_status, "NA")


class DepartmentWiseDocumentRegisterTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="Finance PLC")
        self.admin = User.objects.create_user(
            cif_number="ADM9001", password="Test-Admin-Password-123!",
            email="admin9001@example.invalid", first_name="Test", last_name="Admin",
            company=self.company, role=User.Role.ADMIN,
        )
        self.dept_a = Department.objects.create(company=self.company, code="ADMIN", name="Administration")
        self.dept_b = Department.objects.create(company=self.company, code="ERM", name="Enterprise Risk Management")
        self.uorm_a = User.objects.create_user(
            cif_number="UO9001", password="Test-UORM-Password-123!",
            email="uorm9001@example.invalid", first_name="Dept", last_name="A",
            company=self.company, department=self.dept_a, role=User.Role.UORM,
        )
        self.uorm_b = User.objects.create_user(
            cif_number="UO9002", password="Test-UORM-Password-123!",
            email="uorm9002@example.invalid", first_name="Dept", last_name="B",
            company=self.company, department=self.dept_b, role=User.Role.UORM,
        )
        self.document = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name="Shared Common Policy", criteria=Document.Criteria.COMMON,
            policy_owner="ERM", final_approval_authority="Board",
            workflow_status=Document.WorkflowStatus.APPROVED, submitted_by=self.admin,
        )
        self.document.departments.add(self.dept_a, self.dept_b)

    def test_company_display_name_uses_full_idlc_label(self):
        self.assertEqual(self.company.display_name, "IDLC FPLC")

    def test_admin_register_shows_one_row_per_assigned_department(self):
        self.client.force_login(self.admin)
        response = self.client.get("/documents/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["register_rows"]), 2)
        self.assertContains(response, "IDLC FPLC")
        self.assertContains(response, "Administration")
        self.assertContains(response, "Enterprise Risk Management")
        self.assertContains(response, "Discontinue")

    def test_uorm_register_only_shows_own_department_row(self):
        self.client.force_login(self.uorm_a)
        response = self.client.get("/documents/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["register_rows"]), 1)
        # Register rows use the key "dept" (renamed in the view; test updated 2026-12-10).
        self.assertEqual(response.context["register_rows"][0]["dept"], self.dept_a)
        self.assertNotContains(response, "Enterprise Risk Management")

    def test_admin_can_discontinue_pending_document(self):
        self.document.workflow_status = Document.WorkflowStatus.PENDING
        self.document.save(update_fields=["workflow_status"])
        self.client.force_login(self.admin)
        response = self.client.post(f"/documents/{self.document.pk}/toggle-discontinue/")
        self.assertEqual(response.status_code, 302)
        self.document.refresh_from_db()
        self.assertTrue(self.document.is_discontinued)


class TeamERMApprovedOnlyRegisterTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="TERM", name="Team ERM Test Company")
        self.department = Department.objects.create(
            company=self.company, code="ERM", name="Enterprise Risk Management"
        )
        self.team_erm = User.objects.create_user(
            cif_number="HOD7001",
            password="Test-Team-ERM-Password-123!",
            email="team-erm7001@example.invalid",
            first_name="Team",
            last_name="ERM",
            company=self.company,
            department=self.department,
            role=User.Role.HOD,
        )
        self.approved = self._create_document(
            "Approved ERM Policy", Document.WorkflowStatus.APPROVED
        )
        self.pending = self._create_document(
            "Pending ERM Memo", Document.WorkflowStatus.PENDING
        )
        self.rejected = self._create_document(
            "Rejected ERM Policy", Document.WorkflowStatus.REJECTED
        )

    def _create_document(self, name, workflow_status):
        document = Document.objects.create(
            company=self.company,
            document_type=Document.DocumentType.CORE_POLICY,
            name=name,
            criteria=Document.Criteria.ONE_OFF,
            policy_owner="ERM",
            final_approval_authority="Board",
            workflow_status=workflow_status,
            submitted_by=self.team_erm,
        )
        document.departments.add(self.department)
        return document

    def test_team_erm_register_shows_only_approved_documents(self):
        self.client.force_login(self.team_erm)
        response = self.client.get("/documents/")

        self.assertEqual(response.status_code, 200)
        visible_names = [row["doc"].name for row in response.context["register_rows"]]
        self.assertEqual(visible_names, ["Approved ERM Policy"])
        self.assertContains(response, "Approved ERM Policy")
        self.assertNotContains(response, "Pending ERM Memo")
        self.assertNotContains(response, "Rejected ERM Policy")

    def test_team_erm_register_export_queryset_shows_only_approved_documents(self):
        from .views import _team_erm_register_export_queryset

        request = self.client.get("/documents/export/excel/").wsgi_request
        request.user = self.team_erm
        rows = _team_erm_register_export_queryset(request)

        exported_names = [document.name for document, _department in rows]
        self.assertEqual(exported_names, ["Approved ERM Policy"])


import shutil
import tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from .models import DocumentAttachment

_TEST_MEDIA = tempfile.mkdtemp(prefix="porr-test-media-")


@override_settings(MEDIA_ROOT=_TEST_MEDIA)
class ApprovalWorkflowIntegrityTests(TestCase):
    """SEC-04: approve/reject only PENDING, unchanged, non-discontinued documents;
    edits to approved documents require re-approval."""

    PASSWORD = "Test-Password-123!"

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.dept = Department.objects.create(company=self.company, code="ERM", name="ERM")
        self.uorm = User.objects.create_user(
            cif_number="800001", password=self.PASSWORD, email="uorm@example.invalid",
            first_name="U", company=self.company, department=self.dept, role=User.Role.UORM)
        self.admin = User.objects.create_user(
            cif_number="800002", password=self.PASSWORD, email="admin@example.invalid",
            first_name="A", role=User.Role.ADMIN)
        self.client.force_login(self.admin)

    def _doc(self, status, **extra):
        doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY,
            name=f"{status} policy", criteria=Document.Criteria.ONE_OFF,
            policy_owner="Owner", final_approval_authority="Board",
            validity_mode=Document.ValidityMode.NA,
            workflow_status=status, submitted_by=self.uorm, **extra)
        doc.departments.add(self.dept)
        return doc

    def _version(self, doc):
        doc.refresh_from_db()
        return doc.updated_at.isoformat()

    def test_pending_document_can_be_approved(self):
        doc = self._doc(Document.WorkflowStatus.PENDING)
        r = self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": self._version(doc)})
        self.assertRedirects(r, "/approvals/", fetch_redirect_response=False)
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.APPROVED)
        self.assertEqual(doc.reviewed_by, self.admin)

    def test_pending_document_can_be_rejected_with_reason(self):
        doc = self._doc(Document.WorkflowStatus.PENDING)
        self.client.post(f"/documents/{doc.pk}/reject/",
                         {"review_version": self._version(doc), "rejection_reason": "Missing signature"})
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.REJECTED)
        self.assertEqual(doc.rejection_reason, "Missing signature")

    def test_rejected_document_cannot_be_approved_without_resubmission(self):
        doc = self._doc(Document.WorkflowStatus.REJECTED, rejection_reason="old")
        self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": self._version(doc)})
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.REJECTED)

    def test_approved_document_cannot_be_rejected(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED)
        self.client.post(f"/documents/{doc.pk}/reject/",
                         {"review_version": self._version(doc), "rejection_reason": "x"})
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.APPROVED)

    def test_discontinued_document_cannot_be_approved(self):
        doc = self._doc(Document.WorkflowStatus.PENDING, is_discontinued=True)
        self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": self._version(doc)})
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.PENDING)

    def test_document_changed_after_review_opened_is_not_approved(self):
        doc = self._doc(Document.WorkflowStatus.PENDING)
        seen_version = self._version(doc)
        Document.objects.filter(pk=doc.pk).update(name="Changed by submitter", updated_at=timezone.now())
        r = self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": seen_version}, follow=True)
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.PENDING)
        self.assertContains(r, "changed after you opened it")

    def test_missing_review_version_is_refused(self):
        doc = self._doc(Document.WorkflowStatus.PENDING)
        self.client.post(f"/documents/{doc.pk}/approve/")
        doc.refresh_from_db()
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.PENDING)

    def test_review_page_hides_buttons_for_non_pending(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED)
        r = self.client.get(f"/documents/{doc.pk}/review/")
        self.assertNotContains(r, "Approve Document")
        self.assertContains(r, "Only documents pending approval")

    def test_admin_edit_of_approved_document_requires_reapproval(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED, reviewed_by=self.admin, reviewed_at=timezone.now())
        DocumentAttachment.objects.create(
            document=doc, file=SimpleUploadedFile("a.pdf", b"%PDF-1.4\n"), original_name="a.pdf", size_bytes=9)
        r = self.client.post(f"/documents/{doc.pk}/edit/", {
            "company": self.company.pk, "document_type": Document.DocumentType.CORE_POLICY,
            "name": "Approved policy (extended)", "criteria": Document.Criteria.ONE_OFF,
            "departments": [self.dept.pk], "policy_owner": "Owner", "final_approval_authority": "Board",
            "validity_mode": Document.ValidityMode.NA,
        })
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        doc.refresh_from_db()
        self.assertEqual(doc.name, "Approved policy (extended)")
        self.assertEqual(doc.workflow_status, Document.WorkflowStatus.PENDING)
        self.assertIsNone(doc.reviewed_by)

    def test_discontinued_document_cannot_be_edited(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED, is_discontinued=True)
        r = self.client.get(f"/documents/{doc.pk}/edit/")
        self.assertRedirects(r, "/documents/", fetch_redirect_response=False)


class UormDepartmentAssignmentTests(TestCase):
    """SEC-07: a UORM may only file documents that include their own department."""

    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.own = Department.objects.create(company=self.company, code="ERM", name="ERM")
        self.other1 = Department.objects.create(company=self.company, code="ADM", name="Admin")
        self.other2 = Department.objects.create(company=self.company, code="AM", name="Asset Mgmt")
        self.uorm = User.objects.create_user(
            cif_number="810001", password="Test-Password-123!", email="u810@example.invalid",
            first_name="U", company=self.company, department=self.own, role=User.Role.UORM)

    def _form(self, criteria, departments):
        from .forms import DocumentSubmissionForm
        data = {
            "company": self.company.pk, "document_type": Document.DocumentType.OTHER_POLICY,
            "name": "Test", "criteria": criteria, "departments": [d.pk for d in departments],
            "policy_owner": "Owner", "final_approval_authority": "Board",
            "validity_mode": Document.ValidityMode.NA,
        }
        files = {"attachments": pdf_upload("a.pdf")}
        return DocumentSubmissionForm(data, files, user=self.uorm)

    def test_common_document_only_for_other_departments_is_rejected(self):
        form = self._form(Document.Criteria.COMMON, [self.other1, self.other2])
        self.assertFalse(form.is_valid())
        self.assertIn("must include your own department", str(form.errors["departments"]))

    def test_common_document_including_own_department_is_accepted(self):
        form = self._form(Document.Criteria.COMMON, [self.own, self.other1])
        self.assertTrue(form.is_valid(), form.errors)

    def test_one_off_document_is_forced_to_own_department(self):
        form = self._form(Document.Criteria.ONE_OFF, [self.other1])
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(list(form.cleaned_data["departments"]), [self.own])

    def test_inactive_own_department_cannot_submit(self):
        Department.objects.filter(pk=self.own.pk).update(is_active=False)
        self.uorm.refresh_from_db()
        form = self._form(Document.Criteria.ONE_OFF, [self.other1])
        self.assertFalse(form.is_valid())
        self.assertIn("inactive or not assigned", str(form.non_field_errors()))


@override_settings(MEDIA_ROOT=_TEST_MEDIA)
class AttachmentDownloadAccessTests(TestCase):
    """SEC-14 / SEC-22: discontinued files hidden from UORM; explicit role allow-list."""

    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.dept = Department.objects.create(company=self.company, code="ERM", name="ERM")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Test-Password-123!", email=f"{cif}@example.invalid",
            first_name=cif, role=role, **kw)
        self.uorm = mk("820001", User.Role.UORM, company=self.company, department=self.dept)
        self.hod = mk("820002", User.Role.HOD, company=self.company, department=self.dept)
        self.admin = mk("820003", User.Role.ADMIN)
        self.doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY, name="Policy",
            criteria=Document.Criteria.ONE_OFF, policy_owner="O", final_approval_authority="B",
            validity_mode=Document.ValidityMode.NA, workflow_status=Document.WorkflowStatus.APPROVED,
            submitted_by=self.admin)
        self.doc.departments.add(self.dept)
        self.att = DocumentAttachment.objects.create(
            document=self.doc, file=SimpleUploadedFile("p.pdf", b"%PDF-1.4\n"), original_name="p.pdf", size_bytes=9)
        self.url = f"/attachments/{self.att.pk}/download/"

    def _get(self, user):
        self.client.force_login(user)
        return self.client.get(self.url)

    def test_uorm_can_download_active_approved_document(self):
        self.assertEqual(self._get(self.uorm).status_code, 200)

    def test_uorm_cannot_download_discontinued_document(self):
        Document.objects.filter(pk=self.doc.pk).update(is_discontinued=True)
        self.assertEqual(self._get(self.uorm).status_code, 404)

    def test_admin_can_still_download_discontinued_document(self):
        Document.objects.filter(pk=self.doc.pk).update(is_discontinued=True)
        self.assertEqual(self._get(self.admin).status_code, 200)

    def test_team_erm_cannot_download(self):
        self.assertEqual(self._get(self.hod).status_code, 403)

    def test_unknown_role_is_refused(self):
        User.objects.filter(pk=self.hod.pk).update(role="SOMETHING_ELSE")
        self.hod.refresh_from_db()
        self.assertEqual(self._get(self.hod).status_code, 403)


class PaginationTests(TestCase):
    """O3: long on-screen tables are paginated; exports still contain every row."""

    def setUp(self):
        from documents.models import DocumentDepartment
        self.company = Company.objects.create(code="PAG", name="Pagination Co")
        self.dept = Department.objects.create(company=self.company, code="P1", name="Pag Dept")
        self.admin = User.objects.create_user(
            cif_number="PAG001", password="Test-Password-123!", email="pag@example.invalid",
            first_name="P", role=User.Role.ADMIN)
        common = dict(company=self.company, document_type=Document.DocumentType.CORE_POLICY,
                      criteria=Document.Criteria.ONE_OFF, policy_owner="O", final_approval_authority="B",
                      validity_mode=Document.ValidityMode.NA, submitted_by=self.admin)
        docs = Document.objects.bulk_create(
            [Document(name=f"Approved {i:03d}", workflow_status=Document.WorkflowStatus.APPROVED, **common) for i in range(250)]
            + [Document(name=f"Pending {i:03d}", workflow_status=Document.WorkflowStatus.PENDING, **common) for i in range(120)]
        )
        DocumentDepartment.objects.bulk_create([DocumentDepartment(document=d, department=self.dept) for d in docs])
        self.client.force_login(self.admin)

    def test_register_first_page_has_100_rows(self):
        r = self.client.get("/documents/")
        self.assertEqual(len(r.context["register_rows"]), 100)
        self.assertEqual(r.context["register_rows"][0]["sl"], 1)
        self.assertContains(r, "Page 1 of 3")
        self.assertContains(r, "Showing 1–100 of 250")

    def test_register_last_page_keeps_serial_numbers(self):
        r = self.client.get("/documents/?page=3")
        rows = r.context["register_rows"]
        self.assertEqual(len(rows), 50)
        self.assertEqual([rows[0]["sl"], rows[-1]["sl"]], [201, 250])

    def test_page_links_keep_filters(self):
        r = self.client.get(f"/documents/?company={self.company.pk}")
        self.assertContains(r, f"?company={self.company.pk}&page=2")

    def test_invalid_page_values_do_not_error(self):
        for value in ["abc", "0", "-1", "999"]:
            with self.subTest(page=value):
                self.assertEqual(self.client.get(f"/documents/?page={value}").status_code, 200)

    def test_approval_queue_is_paginated(self):
        r = self.client.get("/approvals/")
        self.assertEqual(len(r.context["documents"]), 100)
        self.assertContains(r, "Page 1 of 2")

    def test_unique_list_html_is_paginated_but_excel_has_every_row(self):
        from io import BytesIO
        from openpyxl import load_workbook
        r = self.client.get("/documents/unique/")
        self.assertEqual(len(r.context["documents"]), 100)
        self.assertEqual(r.context["unique_total"], 250)
        x = self.client.get("/documents/unique/?format=xlsx")
        names = [c.value for ws in load_workbook(BytesIO(x.content)).worksheets
                 for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("Approved ")]
        self.assertEqual(len(names), 250)


from cryptography.fernet import Fernet as _Fernet
from porr_project.testing import make_pdf_bytes, pdf_upload
from django.core.management import call_command

_KEY_A = _Fernet.generate_key().decode()
_KEY_B = _Fernet.generate_key().decode()
_PDF_BYTES = make_pdf_bytes("confidential policy")


@override_settings(MEDIA_ROOT=_TEST_MEDIA, PORR_ATTACHMENT_ENCRYPTION_KEY=_KEY_A)
class AttachmentEncryptionTests(TestCase):
    """SEC-08: uploads are encrypted at rest; downloads return the original file."""

    def setUp(self):
        self.company = Company.objects.create(code="ENC", name="Encryption Co")
        self.dept = Department.objects.create(company=self.company, code="E1", name="Enc Dept")
        self.uorm = User.objects.create_user(
            cif_number="ENC001", password="Test-Password-123!", email="enc@example.invalid",
            first_name="E", company=self.company, department=self.dept, role=User.Role.UORM)
        self.client.force_login(self.uorm)

    def _upload(self, filename="policy.pdf"):
        self.client.post("/documents/new/", {
            "company": self.company.pk, "document_type": "CORE_POLICY", "name": "Encrypted Policy",
            "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
            "final_approval_authority": "B", "validity_mode": "NA",
            "attachments": SimpleUploadedFile(filename, _PDF_BYTES, content_type="application/pdf")})
        return DocumentAttachment.objects.latest("pk")

    def _stored_bytes(self, attachment):
        with attachment.file.open("rb") as handle:
            return handle.read()

    def _download(self, attachment):
        r = self.client.get(f"/attachments/{attachment.pk}/download/")
        return r, b"".join(r.streaming_content) if r.status_code == 200 else b""

    def test_upload_is_encrypted_on_disk(self):
        attachment = self._upload()
        self.assertTrue(attachment.is_encrypted)
        self.assertTrue(attachment.file.name.endswith(".enc"), attachment.file.name)
        stored = self._stored_bytes(attachment)
        self.assertFalse(stored.startswith(b"%PDF"))
        self.assertNotIn(b"confidential", stored)
        self.assertEqual(attachment.size_bytes, len(_PDF_BYTES))

    def test_download_returns_original_pdf(self):
        attachment = self._upload()
        r, body = self._download(attachment)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(body, _PDF_BYTES)
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_non_english_file_name_is_encoded_safely(self):
        attachment = self._upload("নীতি.pdf")
        r, _ = self._download(attachment)
        self.assertIn("filename*=utf-8''", r["Content-Disposition"])

    @override_settings(PORR_ATTACHMENT_ENCRYPTION_KEY="")
    def test_without_key_files_are_stored_plain(self):
        attachment = self._upload()
        self.assertFalse(attachment.is_encrypted)
        self.assertEqual(self._stored_bytes(attachment), _PDF_BYTES)

    def test_wrong_or_missing_key_blocks_download(self):
        attachment = self._upload()
        with self.settings(PORR_ATTACHMENT_ENCRYPTION_KEY=_KEY_B):
            self.assertEqual(self._download(attachment)[0].status_code, 404)
        with self.settings(PORR_ATTACHMENT_ENCRYPTION_KEY=""):
            self.assertEqual(self._download(attachment)[0].status_code, 403)

    def test_encrypt_existing_command(self):
        with self.settings(PORR_ATTACHMENT_ENCRYPTION_KEY=""):
            plain = self._upload()
        old_name = plain.file.name
        call_command("encrypt_existing_attachments", "--dry-run", stdout=io.StringIO())
        plain.refresh_from_db()
        self.assertFalse(plain.is_encrypted)  # dry run changes nothing
        call_command("encrypt_existing_attachments", stdout=io.StringIO())
        plain.refresh_from_db()
        self.assertTrue(plain.is_encrypted)
        self.assertFalse(plain.file.storage.exists(old_name))  # plaintext removed
        self.assertEqual(self._download(plain)[1], _PDF_BYTES)

    def test_key_rotation(self):
        attachment = self._upload()  # encrypted with key A
        with self.settings(PORR_ATTACHMENT_ENCRYPTION_KEY=f"{_KEY_B},{_KEY_A}"):
            call_command("rotate_attachment_keys", stdout=io.StringIO())
        attachment.refresh_from_db()
        with self.settings(PORR_ATTACHMENT_ENCRYPTION_KEY=_KEY_B):  # old key removed
            self.assertEqual(self._download(attachment)[1], _PDF_BYTES)


from .pdf_safety import find_active_content


@override_settings(MEDIA_ROOT=_TEST_MEDIA)
class UploadSafetyTests(TestCase):
    """SEC-09: dangerous PDFs and oversized uploads are refused."""

    def setUp(self):
        self.company = Company.objects.create(code="UPS", name="Upload Safety Co")
        self.dept = Department.objects.create(company=self.company, code="U1", name="Upload Dept")
        self.uorm = User.objects.create_user(
            cif_number="UPS001", password="Test-Password-123!", email="ups@example.invalid",
            first_name="U", company=self.company, department=self.dept, role=User.Role.UORM)
        self.client.force_login(self.uorm)

    def _post(self, *files):
        before = Document.objects.count()
        r = self.client.post("/documents/new/", {
            "company": self.company.pk, "document_type": "CORE_POLICY", "name": "Upload test",
            "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
            "final_approval_authority": "B", "validity_mode": "NA", "attachments": list(files)})
        return r, Document.objects.count() - before

    def test_clean_pdf_is_accepted(self):
        self.assertEqual(find_active_content(make_pdf_bytes()), [])
        _, created = self._post(pdf_upload())
        self.assertEqual(created, 1)

    def test_unsafe_pdfs_are_detected(self):
        cases = {
            "javascript": make_pdf_bytes(open_action="<</S/JavaScript/JS(app.alert(1))>>"),
            "launch": make_pdf_bytes(open_action="<</S/Launch/F(calc.exe)>>"),
            "embedded": make_pdf_bytes(embedded_file=True),
            "password": make_pdf_bytes(password="secret"),
            "not-a-pdf": b"%PDF-1.4\nthis is not really a pdf",
        }
        for label, data in cases.items():
            with self.subTest(label=label):
                self.assertTrue(find_active_content(data), f"{label} PDF was not flagged")

    def test_obfuscated_javascript_name_is_detected(self):
        data = make_pdf_bytes(open_action="<</S/JavaScript/JS(app.alert(1))>>").replace(b"/JavaScript", b"/J#61vaScript")
        self.assertIn("JavaScript", find_active_content(data))

    def test_unsafe_pdf_upload_is_rejected_with_message(self):
        r, created = self._post(pdf_upload("evil.pdf", make_pdf_bytes(open_action="<</S/JavaScript/JS(app.alert(1))>>")))
        self.assertEqual(created, 0)
        self.assertContains(r, "evil.pdf was rejected because it contains JavaScript")

    @override_settings(PORR_MAX_UPLOAD_REQUEST_BYTES=50_000)
    def test_oversized_request_gets_413_before_processing(self):
        big = pdf_upload("big.pdf", make_pdf_bytes() + b"\n%" + b"0" * 80_000)
        r, created = self._post(big)
        self.assertEqual(r.status_code, 413)
        self.assertEqual(created, 0)
        self.assertContains(r, "too large", status_code=413)

    def test_more_than_two_files_in_one_request_is_refused(self):
        r, created = self._post(pdf_upload("1.pdf"), pdf_upload("2.pdf"), pdf_upload("3.pdf"))
        self.assertEqual(created, 0)
        self.assertEqual(r.status_code, 400)


class SmallHardeningTests(TestCase):
    """SEC-16/18/19/22/24 regression tests."""

    def setUp(self):
        from organization.models import Division
        self.company = Company.objects.create(code="HRD", name="Hardening Co")
        self.dept = Department.objects.create(company=self.company, code="H1", name="Hard Dept")
        self.division = Division.objects.create(company=self.company, name="Hard Division")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Strong-Password-123!", email=f"{cif}@example.invalid", first_name=cif, role=role, **kw)
        self.admin = mk("HRD01", User.Role.ADMIN)
        self.uorm = mk("HRD02", User.Role.UORM, company=self.company, department=self.dept)
        self.hod = mk("HRD03", User.Role.HOD, company=self.company, department=self.dept)
        self.dh = mk("HRD04", User.Role.DIVISION_HEAD, division=self.division)

    def test_non_admin_gets_403_not_login_redirect(self):  # SEC-24
        self.client.force_login(self.uorm)
        for url in ["/users/", "/users/new/", "/users/role-permissions/", "/organization/divisions/", "/audit/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_unknown_role_sees_no_documents(self):  # SEC-22
        from documents.views import visible_documents
        from django.core.exceptions import PermissionDenied
        User.objects.filter(pk=self.uorm.pk).update(role="SOMETHING_ELSE")
        self.uorm.refresh_from_db()
        with self.assertRaises(PermissionDenied):
            visible_documents(self.uorm)

    def test_division_deactivated_via_edit_disables_heads(self):  # SEC-16
        self.client.force_login(self.admin)
        self.client.post(f"/organization/divisions/{self.division.pk}/edit/",
                         {"company": self.company.pk, "name": "Hard Division", "code": "", "departments": []})
        self.dh.refresh_from_db()
        self.assertFalse(self.dh.is_active)

    def test_reactivating_head_of_inactive_division_shows_message(self):  # SEC-16
        from organization.models import Division
        Division.objects.filter(pk=self.division.pk).update(is_active=False)
        User.objects.filter(pk=self.dh.pk).update(is_active=False)
        self.client.force_login(self.admin)
        r = self.client.post(f"/users/{self.dh.pk}/toggle-status/", follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "cannot be activated")
        self.dh.refresh_from_db()
        self.assertFalse(self.dh.is_active)

    def test_team_erm_dashboard_respects_global_read_switch(self):  # SEC-16
        from accounts.models import RolePermissionSettings
        other = Company.objects.create(code="OTH", name="Other Co")
        settings_obj = RolePermissionSettings.current()
        settings_obj.team_erm_global_read = False
        settings_obj.save()
        self.client.force_login(self.hod)
        r = self.client.get("/dashboard/")
        names = [s["company"].code for s in r.context["company_summaries"]]
        self.assertEqual(names, ["HRD"])
        self.assertNotIn(other.code, names)

    def test_new_accounts_must_change_password_first(self):  # SEC-18
        self.client.force_login(self.admin)
        self.client.post("/users/new/", {
            "first_name": "N", "last_name": "U", "cif_number": "HRD09", "email": "hrd09@example.invalid",
            "company": self.company.pk, "department": self.dept.pk, "role": "UORM",
            "password": "Admin-Chosen-Pass-123!", "password_confirm": "Admin-Chosen-Pass-123!"})
        new_user = User.objects.get(cif_number="HRD09")
        self.assertTrue(new_user.must_change_password)
        self.client.force_login(new_user)
        self.assertRedirects(self.client.get("/dashboard/"), "/account/change-password/", fetch_redirect_response=False)
        self.client.post("/account/change-password/", {"old_password": "Admin-Chosen-Pass-123!",
                         "new_password1": "Users-Own-Pass-456!", "new_password2": "Users-Own-Pass-456!"})
        new_user.refresh_from_db()
        self.assertFalse(new_user.must_change_password)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)

    def test_password_change_requires_12_characters(self):  # SEC-18
        self.client.force_login(self.uorm)
        r = self.client.post("/account/change-password/", {"old_password": "Strong-Password-123!",
                             "new_password1": "Short-9x!", "new_password2": "Short-9x!"})
        self.assertContains(r, "at least 12 characters")

    def test_register_pdf_handles_markup_in_user_name(self):  # SEC-19
        User.objects.filter(pk=self.hod.pk).update(first_name="R&D <b>", last_name="Team")
        self.hod.refresh_from_db()
        self.client.force_login(self.hod)
        r = self.client.get("/documents/export/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")


@override_settings(MEDIA_ROOT=_TEST_MEDIA)
class AttachmentRemovalAndAtomicSaveTests(TestCase):
    """F10: attachments can be removed/replaced; F9: a failed save leaves nothing behind."""

    def setUp(self):
        self.company = Company.objects.create(code="ATM", name="Atomic Co")
        self.dept = Department.objects.create(company=self.company, code="A1", name="Atomic Dept")
        self.uorm = User.objects.create_user(
            cif_number="ATM001", password="Test-Password-123!", email="atm@example.invalid",
            first_name="A", company=self.company, department=self.dept, role=User.Role.UORM)
        self.client.force_login(self.uorm)

    def _form_data(self, **extra):
        data = {"company": self.company.pk, "document_type": "CORE_POLICY", "name": "Atomic Policy",
                "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
                "final_approval_authority": "B", "validity_mode": "NA"}
        data.update(extra)
        return data

    def _doc_with_two_files(self):
        self.client.post("/documents/new/", self._form_data(attachments=[pdf_upload("one.pdf"), pdf_upload("two.pdf")]))
        return Document.objects.get(name="Atomic Policy")

    def test_replace_a_file_when_two_already_exist(self):
        from audit.models import AuditEvent
        doc = self._doc_with_two_files()
        old = doc.attachments.get(original_name="one.pdf")
        old_path = old.file.name
        # TestCase never commits, so run the on-commit file deletion explicitly.
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/documents/{doc.pk}/edit/", self._form_data(
                remove_attachments=[old.pk], attachments=[pdf_upload("three.pdf")]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(sorted(doc.attachments.values_list("original_name", flat=True)), ["three.pdf", "two.pdf"])
        self.assertFalse(old.file.storage.exists(old_path))  # file removed after commit
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.ATTACHMENT_REMOVE, object_id=str(old.pk)).exists())

    def test_cannot_remove_every_file(self):
        doc = self._doc_with_two_files()
        ids = list(doc.attachments.values_list("pk", flat=True))
        r = self.client.post(f"/documents/{doc.pk}/edit/", self._form_data(remove_attachments=ids))
        self.assertContains(r, "At least one PDF attachment is mandatory.")
        self.assertEqual(doc.attachments.count(), 2)

    def test_removing_another_documents_attachment_is_ignored(self):
        doc = self._doc_with_two_files()
        other = Document.objects.create(company=self.company, document_type="CORE_POLICY", name="Other",
                                        criteria="ONE_OFF", policy_owner="O", final_approval_authority="B",
                                        validity_mode="NA", submitted_by=self.uorm)
        foreign = DocumentAttachment.objects.create(document=other, file=pdf_upload("f.pdf"), original_name="f.pdf", size_bytes=9)
        self.client.post(f"/documents/{doc.pk}/edit/", self._form_data(remove_attachments=[foreign.pk]))
        self.assertTrue(DocumentAttachment.objects.filter(pk=foreign.pk).exists())

    def test_failed_save_rolls_back_everything(self):
        from unittest import mock
        from documents import attachment_crypto
        real_store = attachment_crypto.store_attachment
        calls = {"n": 0}

        def store_then_fail(document, uploaded):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("disk full")
            return real_store(document, uploaded)

        import os
        before_files = sum(len(f) for _, _, f in os.walk(_TEST_MEDIA))
        with mock.patch("documents.views.store_attachment", side_effect=store_then_fail):
            with self.assertRaises(RuntimeError):
                self.client.post("/documents/new/", self._form_data(attachments=[pdf_upload("a.pdf"), pdf_upload("b.pdf")]))
        self.assertFalse(Document.objects.filter(name="Atomic Policy").exists())
        self.assertEqual(DocumentAttachment.objects.count(), 0)
        self.assertEqual(sum(len(f) for _, _, f in os.walk(_TEST_MEDIA)), before_files)  # no orphan file


@override_settings(MEDIA_ROOT=_TEST_MEDIA, PORR_ATTACHMENT_ENCRYPTION_KEY=_KEY_A)
class AttachmentInlineViewTests(TestCase):
    """PDFs open in the browser (new tab) for reading; Download still saves a copy."""

    def setUp(self):
        self.company = Company.objects.create(code="VIW", name="View Co")
        self.dept = Department.objects.create(company=self.company, code="V1", name="View Dept")
        self.other_dept = Department.objects.create(company=self.company, code="V2", name="Other Dept")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password="Test-Password-123!", email=f"{cif}@example.invalid", first_name=cif, role=role, **kw)
        self.admin = mk("VIW01", User.Role.ADMIN)
        self.uorm = mk("VIW02", User.Role.UORM, company=self.company, department=self.dept)
        self.other_uorm = mk("VIW03", User.Role.UORM, company=self.company, department=self.other_dept)
        self.hod = mk("VIW04", User.Role.HOD, company=self.company, department=self.dept)
        self.client.force_login(self.uorm)
        self.client.post("/documents/new/", {
            "company": self.company.pk, "document_type": "CORE_POLICY", "name": "Readable Policy",
            "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
            "final_approval_authority": "B", "validity_mode": "NA",
            "attachments": SimpleUploadedFile("নীতি policy.pdf", _PDF_BYTES, content_type="application/pdf")})
        self.doc = Document.objects.get(name="Readable Policy")
        self.att = self.doc.attachments.get()
        Document.objects.filter(pk=self.doc.pk).update(workflow_status=Document.WorkflowStatus.APPROVED)

    def _get(self, user, kind="view"):
        self.client.force_login(user)
        return self.client.get(f"/attachments/{self.att.pk}/{kind}/")

    def test_admin_can_read_pdf_inline(self):
        r = self._get(self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r["Content-Disposition"].startswith("inline"), r["Content-Disposition"])
        self.assertIn("filename*=utf-8''", r["Content-Disposition"])  # name kept for "Download" in the reader
        self.assertEqual(b"".join(r.streaming_content), _PDF_BYTES)    # decrypted on the fly
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Content-Security-Policy", r)  # HTML policy would block the PDF reader

    def test_download_still_saves_a_copy(self):
        r = self._get(self.admin, "download")
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertIn("no-store", r["Cache-Control"])

    def test_view_uses_the_same_permissions_as_download(self):
        self.assertEqual(self._get(self.uorm).status_code, 200)        # own department
        self.assertEqual(self._get(self.other_uorm).status_code, 403)  # other department
        self.assertEqual(self._get(self.hod).status_code, 403)         # Team ERM never opens files
        Document.objects.filter(pk=self.doc.pk).update(is_discontinued=True)
        self.assertEqual(self._get(self.uorm).status_code, 404)        # withdrawn from users
        self.assertEqual(self._get(self.admin).status_code, 200)       # admins keep access
        self.client.logout()
        r = self.client.get(f"/attachments/{self.att.pk}/view/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/?next=", r["Location"])

    def test_viewing_is_audited_separately(self):
        from audit.models import AuditEvent
        self._get(self.admin)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.ATTACHMENT_VIEW, actor=self.admin,
                                                  object_id=str(self.att.pk)).exists())

    def test_review_and_edit_pages_open_pdf_in_new_tab_with_download_option(self):
        self.client.force_login(self.admin)
        for url in (f"/documents/{self.doc.pk}/review/", f"/documents/{self.doc.pk}/edit/"):
            with self.subTest(url=url):
                page = self.client.get(url).content.decode()
                self.assertIn(f'href="/attachments/{self.att.pk}/view/" target="_blank" rel="noopener noreferrer"', page)
                self.assertIn(f'href="/attachments/{self.att.pk}/download/"', page)

    def test_html_pages_keep_their_content_security_policy(self):
        self.client.force_login(self.admin)
        self.assertIn("script-src 'self'", self.client.get(f"/documents/{self.doc.pk}/review/")["Content-Security-Policy"])
