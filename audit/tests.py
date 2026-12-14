import shutil
import tempfile
from datetime import date, timedelta

from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import RolePermissionSettings, User
from documents.models import Document, DocumentAttachment
from organization.models import Company, Department, Division

from porr_project.testing import pdf_upload

from .models import AuditEvent

_MEDIA = tempfile.mkdtemp(prefix="porr-audit-media-")
PASSWORD = "Strong-Audit-Password-123!"
A = AuditEvent.Action


@override_settings(MEDIA_ROOT=_MEDIA)
class AuditTrailTests(TestCase):
    """SEC-05: every security/compliance-relevant action leaves an append-only record."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    def setUp(self):
        self.company = Company.objects.create(code="AUD", name="Audit Co")
        self.dept = Department.objects.create(company=self.company, code="D1", name="Dept 1")
        self.dept2 = Department.objects.create(company=self.company, code="D2", name="Dept 2")
        mk = lambda cif, role, **kw: User.objects.create_user(
            cif_number=cif, password=PASSWORD, email=f"{cif}@example.invalid", first_name=cif, role=role, **kw)
        self.admin = mk("AUD001", User.Role.ADMIN)
        self.uorm = mk("AUD002", User.Role.UORM, company=self.company, department=self.dept)

    def _pdf(self, name="a.pdf"):
        return pdf_upload(name)

    def _doc(self, status=Document.WorkflowStatus.PENDING):
        doc = Document.objects.create(
            company=self.company, document_type=Document.DocumentType.CORE_POLICY, name="Policy X",
            criteria=Document.Criteria.ONE_OFF, policy_owner="O", final_approval_authority="B",
            validity_mode=Document.ValidityMode.NA, workflow_status=status, submitted_by=self.uorm)
        doc.departments.add(self.dept)
        return doc

    def _last(self, action):
        return AuditEvent.objects.filter(action=action).first()

    # --- authentication ---
    def test_login_logout_and_failed_login_are_recorded(self):
        self.client.post("/", {"cif_number": "AUD002", "password": "wrong"})
        failed = self._last(A.LOGIN_FAILED)
        self.assertEqual(failed.object_id, "AUD002")
        self.assertNotIn("wrong", str(failed.changes) + failed.description)  # never store passwords
        self.client.post("/", {"cif_number": "AUD002", "password": PASSWORD})
        self.assertEqual(self._last(A.LOGIN_SUCCESS).actor, self.uorm)
        self.client.post("/logout/")
        self.assertEqual(self._last(A.LOGOUT).actor_cif, "AUD002")

    # --- documents ---
    def test_document_create_and_upload_are_recorded(self):
        self.client.force_login(self.uorm)
        self.client.post("/documents/new/", {
            "company": self.company.pk, "document_type": "CORE_POLICY", "name": "New Policy",
            "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
            "final_approval_authority": "B", "validity_mode": "NA", "attachments": self._pdf()})
        created = self._last(A.DOCUMENT_CREATE)
        self.assertEqual(created.actor, self.uorm)
        self.assertEqual(created.changes["name"]["after"], "New Policy")
        self.assertEqual(created.changes["workflow_status"]["after"], "PENDING")
        self.assertTrue(self._last(A.ATTACHMENT_UPLOAD))

    def test_document_edit_records_before_and_after(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED)
        DocumentAttachment.objects.create(document=doc, file=self._pdf(), original_name="a.pdf", size_bytes=9)
        self.client.force_login(self.admin)
        self.client.post(f"/documents/{doc.pk}/edit/", {
            "company": self.company.pk, "document_type": "CORE_POLICY", "name": "Policy X v2",
            "criteria": "ONE_OFF", "departments": [self.dept.pk], "policy_owner": "O",
            "final_approval_authority": "B", "validity_mode": "NA"})
        edit = self._last(A.DOCUMENT_EDIT)
        self.assertEqual(edit.changes["name"], {"before": "Policy X", "after": "Policy X v2"})
        self.assertEqual(edit.changes["workflow_status"], {"before": "APPROVED", "after": "PENDING"})
        self.assertNotIn("policy_owner", edit.changes)  # unchanged fields are not listed

    def test_approve_and_reject_are_recorded(self):
        self.client.force_login(self.admin)
        doc = self._doc()
        doc.refresh_from_db()
        self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": doc.updated_at.isoformat()})
        self.assertEqual(self._last(A.DOCUMENT_APPROVE).object_id, str(doc.pk))
        doc2 = self._doc()
        doc2.refresh_from_db()
        self.client.post(f"/documents/{doc2.pk}/reject/",
                         {"review_version": doc2.updated_at.isoformat(), "rejection_reason": "Unsigned"})
        self.assertIn("Unsigned", self._last(A.DOCUMENT_REJECT).description)

    def test_failed_approval_is_not_recorded_as_approval(self):
        self.client.force_login(self.admin)
        doc = self._doc(Document.WorkflowStatus.REJECTED)
        self.client.post(f"/documents/{doc.pk}/approve/", {"review_version": "x"})
        self.assertFalse(AuditEvent.objects.filter(action=A.DOCUMENT_APPROVE).exists())

    def test_discontinue_history_survives_reinstatement(self):
        self.client.force_login(self.admin)
        doc = self._doc(Document.WorkflowStatus.APPROVED)
        self.client.post(f"/documents/{doc.pk}/toggle-discontinue/")
        self.client.post(f"/documents/{doc.pk}/toggle-discontinue/")
        self.assertEqual(self._last(A.DOCUMENT_DISCONTINUE).actor, self.admin)
        self.assertEqual(self._last(A.DOCUMENT_REINSTATE).actor, self.admin)

    def test_attachment_download_is_recorded(self):
        doc = self._doc(Document.WorkflowStatus.APPROVED)
        att = DocumentAttachment.objects.create(document=doc, file=self._pdf(), original_name="a.pdf", size_bytes=9)
        self.client.force_login(self.uorm)
        self.client.get(f"/attachments/{att.pk}/download/")
        self.assertEqual(self._last(A.ATTACHMENT_DOWNLOAD).actor, self.uorm)

    # --- users and permissions ---
    def test_user_create_toggle_and_password_change_are_recorded(self):
        self.client.force_login(self.admin)
        self.client.post("/users/new/", {
            "first_name": "N", "last_name": "U", "cif_number": "AUD009", "email": "aud009@example.invalid",
            "company": self.company.pk, "department": self.dept.pk, "role": "UORM",
            "password": "Another-Strong-Pass-123!", "password_confirm": "Another-Strong-Pass-123!"})
        self.assertEqual(self._last(A.USER_CREATE).object_repr.split(" ")[0], "AUD009")
        self.client.post(f"/users/{self.uorm.pk}/toggle-status/")
        self.assertEqual(self._last(A.USER_DEACTIVATE).changes["is_active"], {"before": True, "after": False})
        self.client.force_login(self.admin)
        self.client.post("/account/change-password/", {
            "old_password": PASSWORD, "new_password1": "Changed-Strong-Pass-456!", "new_password2": "Changed-Strong-Pass-456!"})
        self.assertEqual(self._last(A.PASSWORD_CHANGE).actor, self.admin)

    def test_permission_change_records_only_changed_flags(self):
        RolePermissionSettings.current()
        self.client.force_login(self.admin)
        self.client.post("/users/role-permissions/", {
            "team_erm_global_read": "on", "team_erm_report_download": "on",
            "borg_sorg_global_read": "on", "borg_sorg_report_download": "on"})
        self.assertEqual(self._last(A.PERMISSIONS_CHANGE).changes,
                         {"borg_sorg_global_read": {"before": False, "after": True}})

    def test_division_deactivation_records_disabled_heads(self):
        division = Division.objects.create(company=self.company, name="Div A")
        User.objects.create_user(cif_number="AUD050", password=PASSWORD, email="aud050@example.invalid",
                                 first_name="H", role=User.Role.DIVISION_HEAD, division=division)
        self.client.force_login(self.admin)
        self.client.post(f"/organization/divisions/{division.pk}/toggle-status/")
        event = self._last(A.DIVISION_STATUS)
        self.assertIn("AUD050", event.description)

    # --- integrity and access ---
    def test_audit_events_cannot_be_modified_or_deleted(self):
        self.client.force_login(self.admin)
        self.client.post(f"/users/{self.uorm.pk}/toggle-status/")
        event = AuditEvent.objects.first()
        event.description = "tampered"
        with self.assertRaises(PermissionDenied):
            event.save()
        with self.assertRaises(PermissionDenied):
            event.delete()

    def test_audit_log_page_is_admin_only_and_filterable(self):
        self.client.force_login(self.admin)
        self.client.post(f"/users/{self.uorm.pk}/toggle-status/")
        r = self.client.get("/audit/?action=USER_DEACTIVATE&actor=AUD001&from=2000-01-01&to=2999-12-31")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["events"]), 1)
        self.assertEqual(self.client.get("/audit/?from=2025-02-30&action=<script>").status_code, 200)
        other_uorm = User.objects.create_user(
            cif_number="AUD003", password=PASSWORD, email="aud003@example.invalid", first_name="O",
            role=User.Role.UORM, company=self.company, department=self.dept2)
        self.client.force_login(other_uorm)  # an active non-admin user
        self.assertEqual(self.client.get("/audit/").status_code, 403)


class AuditDatabaseProtectionTests(TestCase):
    """Bulk UPDATE/DELETE bypass model methods; database triggers must still refuse them."""

    def test_bulk_update_and_delete_are_refused_by_the_database(self):
        from django.db import DatabaseError, transaction
        AuditEvent.objects.create(action=A.LOGIN_FAILED, object_id="X", description="original")
        for operation in (lambda: AuditEvent.objects.update(description="tampered"),
                          lambda: AuditEvent.objects.all().delete()):
            with self.assertRaises(DatabaseError), transaction.atomic():
                operation()
        self.assertEqual(AuditEvent.objects.get().description, "original")

    def test_user_with_audit_history_cannot_be_hard_deleted(self):
        from django.db.models import ProtectedError
        user = User.objects.create_user(cif_number="AUD777", password=PASSWORD, email="a777@example.invalid",
                                        first_name="D", role=User.Role.ADMIN)
        AuditEvent.objects.create(actor=user, actor_cif=user.cif_number, action=A.LOGIN_SUCCESS)
        with self.assertRaises(ProtectedError):
            user.delete()


class AuditTriggerPresenceTests(TestCase):
    """Guards against a future migration rebuilding the audit table and silently dropping the triggers."""

    def test_append_only_triggers_exist(self):
        from django.db import connection
        if connection.vendor != "sqlite":
            self.skipTest("trigger introspection written for SQLite")
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='audit_auditevent'")
            names = {row[0] for row in cursor.fetchall()}
        self.assertEqual(names, {"audit_no_update", "audit_no_delete"})
