from django.test import TestCase
from organization.models import Company, Department
from accounts.models import User
from accounts.forms import UserCreateForm

class UserCompanyDepartmentTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        self.department = Department.objects.create(
            company=self.company, code="ERM", name="Enterprise Risk Management (ERM)"
        )

    def test_user_is_assigned_to_company_and_department(self):
        user = User.objects.create_user(
            cif_number="123456", password="Strong-Test-Password-123!",
            email="test@example.invalid", first_name="Test",
            company=self.company, department=self.department
        )
        self.assertEqual(user.company, self.company)
        self.assertEqual(user.department, self.department)

    def test_user_cannot_be_assigned_to_another_company_department(self):
        other_company = Company.objects.create(code="SL", name="IDLC Securities Limited")
        other_department = Department.objects.create(
            company=other_company, code="SL-OPS", name="Operations - IDLCSL"
        )
        user = User(
            cif_number="123457", email="test2@example.invalid",
            company=self.company, department=other_department
        )
        with self.assertRaises(ValueError):
            user.save()


class DivisionHeadRoleTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="DIVCO", name="Division Test Company")
        from organization.models import Division
        self.division = Division.objects.create(company=self.company, name="Operations Division")

    def test_division_head_is_assigned_to_one_division_and_company_is_derived(self):
        user = User.objects.create_user(
            cif_number="DIV001", password="Strong-Division-Password-123!",
            email="division.head@example.invalid", first_name="Division",
            last_name="Head", role=User.Role.DIVISION_HEAD, division=self.division,
        )
        self.assertEqual(user.division, self.division)
        self.assertEqual(user.company, self.company)
        self.assertIsNone(user.department)

    def test_division_head_can_be_created_before_division_assignment(self):
        user = User.objects.create_user(
            cif_number="DIV002", password="Strong-Division-Password-123!",
            email="pending.division@example.invalid", first_name="Pending",
            role=User.Role.DIVISION_HEAD, company=self.company,
        )
        self.assertIsNone(user.division)
        self.assertEqual(user.company, self.company)
        self.assertIsNone(user.department)

    def test_division_head_assignment_derives_company_and_clears_department(self):
        department = Department.objects.create(
            company=self.company, code="OPS", name="Operations"
        )
        user = User.objects.create_user(
            cif_number="DIV003", password="Strong-Division-Password-123!",
            email="assigned.division@example.invalid", first_name="Assigned",
            role=User.Role.DIVISION_HEAD, company=self.company,
        )
        user.department = department
        user.division = self.division
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.division, self.division)
        self.assertEqual(user.company, self.company)
        self.assertIsNone(user.department)


class UserRegistrationDivisionHeadFormTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(code="REGCO", name="Registration Company")
        self.department = Department.objects.create(
            company=self.company, code="REG-ADM", name="Administration"
        )

    def test_registration_form_keeps_old_fields_and_has_no_division_selector(self):
        form = UserCreateForm()
        self.assertIn("company", form.fields)
        self.assertIn("department", form.fields)
        self.assertIn("role", form.fields)
        self.assertNotIn("division", form.fields)

    def test_department_queryset_loads_for_selected_company(self):
        form = UserCreateForm(data={
            "first_name": "New", "last_name": "Head",
            "cif_number": "REG001", "email": "reg001@example.invalid",
            "company": str(self.company.pk), "department": str(self.department.pk),
            "role": User.Role.DIVISION_HEAD,
            "password": "Strong-Registration-Password-123!",
            "password_confirm": "Strong-Registration-Password-123!",
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.role, User.Role.DIVISION_HEAD)
        self.assertEqual(user.company, self.company)
        self.assertIsNone(user.department)
        self.assertIsNone(user.division)


class LoginBruteForceProtectionTests(TestCase):
    """SEC-03: repeated wrong passwords must lock the CIF/IP combination."""

    PASSWORD = "Strong-Test-Password-123!"

    def setUp(self):
        from django.conf import settings
        self.limit = settings.AXES_FAILURE_LIMIT
        company = Company.objects.create(code="FPLC", name="IDLC Finance PLC")
        department = Department.objects.create(company=company, code="ERM", name="Enterprise Risk Management")
        for cif in ("700001", "700002"):
            User.objects.create_user(
                cif_number=cif, password=self.PASSWORD, email=f"{cif}@example.invalid",
                first_name="Lock", company=company, department=department,
            )

    def _login(self, cif, password):
        return self.client.post("/", {"cif_number": cif, "password": password})

    def test_correct_password_is_refused_after_failure_limit(self):
        for i in range(self.limit):
            self._login("700001", f"wrong-{i}")
        response = self._login("700001", self.PASSWORD)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many failed sign-in attempts", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_does_not_affect_other_accounts(self):
        for i in range(self.limit):
            self._login("700001", f"wrong-{i}")
        response = self._login("700002", self.PASSWORD)
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

    def test_successful_login_resets_failure_counter(self):
        for i in range(self.limit - 1):
            self._login("700001", f"wrong-{i}")
        self.assertRedirects(self._login("700001", self.PASSWORD), "/dashboard/", fetch_redirect_response=False)
        self.client.post("/logout/")
        for i in range(self.limit - 1):
            self._login("700001", f"wrong-again-{i}")
        self.assertRedirects(self._login("700001", self.PASSWORD), "/dashboard/", fetch_redirect_response=False)

    def test_wrong_password_below_limit_shows_normal_error(self):
        response = self._login("700001", "wrong")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid CIF Number or Password.")


class SessionSecurityTests(TestCase):
    """SEC-10: sessions end on idle timeout and when the browser closes."""

    def setUp(self):
        company = Company.objects.create(code="SES", name="Session Co")
        department = Department.objects.create(company=company, code="S1", name="Session Dept")
        User.objects.create_user(cif_number="900001", password="Strong-Test-Password-123!",
                                 email="ses@example.invalid", first_name="S", company=company, department=department)

    def test_session_cookie_is_browser_session_with_idle_timeout(self):
        from django.conf import settings
        r = self.client.post("/", {"cif_number": "900001", "password": "Strong-Test-Password-123!"})
        cookie = r.cookies["sessionid"]
        self.assertEqual(cookie["max-age"], "")           # no persistent expiry: ends with the browser
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(self.client.session.get_expiry_age(), settings.SESSION_COOKIE_AGE)
        self.assertEqual(settings.SESSION_COOKIE_AGE, 30 * 60)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)  # activity extends the session

    def test_decryption_failure_is_logged(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from cryptography.fernet import Fernet
        from documents.models import Document, DocumentAttachment
        import tempfile, shutil
        media = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=media, PORR_ATTACHMENT_ENCRYPTION_KEY=Fernet.generate_key().decode()):
                admin = User.objects.create_user(cif_number="900002", password="x-Strong-Pass-123!",
                                                 email="a9@example.invalid", first_name="A", role=User.Role.ADMIN)
                doc = Document.objects.create(company=Company.objects.get(code="SES"), document_type="CORE_POLICY",
                                              name="D", criteria="ONE_OFF", policy_owner="O", final_approval_authority="B",
                                              validity_mode="NA", workflow_status="APPROVED", submitted_by=admin)
                att = DocumentAttachment.objects.create(document=doc, file=SimpleUploadedFile("x.enc", b"not-a-token"),
                                                        original_name="x.pdf", size_bytes=11, is_encrypted=True)
                self.client.force_login(admin)
                with self.assertLogs("porr.security", level="ERROR") as logs:
                    self.assertEqual(self.client.get(f"/attachments/{att.pk}/download/").status_code, 404)
                self.assertIn("could not be decrypted", logs.output[0])
        finally:
            shutil.rmtree(media, ignore_errors=True)


class ContentSecurityPolicyTests(TestCase):
    """SEC-23 / CSP: strict policy header, and no template reintroduces inline script."""

    def test_security_headers_present(self):
        r = self.client.get("/")
        csp = r["Content-Security-Policy"]
        for directive in ("default-src 'self'", "script-src 'self'", "object-src 'none'", "frame-ancestors 'none'"):
            self.assertIn(directive, csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("camera=()", r["Permissions-Policy"])

    def test_templates_have_no_inline_scripts_handlers_or_external_assets(self):
        import re
        from pathlib import Path
        from django.conf import settings
        offenders = []
        patterns = {
            "inline <script>": re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*type=\"application/json\")[^>]*>", re.I),
            "inline event handler": re.compile(r"\son[a-z]+\s*=\s*[\"']", re.I),
            "javascript: URL": re.compile(r"javascript:", re.I),
            "external asset": re.compile(r"(?:src|href)=\"https?://", re.I),
        }
        for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            for label, pattern in patterns.items():
                if pattern.search(text):
                    offenders.append(f"{path.name}: {label}")
        self.assertEqual(offenders, [], "Move scripts to static/js and use data-* attributes (see static/js/common.js)")


from django.test import override_settings as _override


# OTP_TOTP_THROTTLE_FACTOR=60: the throttle after a wrong code lasts a minute, so the
# "still throttled" assertion never depends on how fast the test machine is.
@_override(PORR_MFA_REQUIRED_ROLES=["ADMIN", "SUPER_ADMIN"], OTP_TOTP_THROTTLE_FACTOR=60)
class TwoFactorSignInTests(TestCase):
    """Phase 3: PoRR Desk / Super Admin need an authenticator code after the password."""

    PASSWORD = "Strong-Test-Password-123!"

    def setUp(self):
        company = Company.objects.create(code="MFA", name="MFA Co")
        department = Department.objects.create(company=company, code="M1", name="MFA Dept")
        self.admin = User.objects.create_user(cif_number="MFA001", password=self.PASSWORD, email="mfa1@example.invalid",
                                              first_name="A", role=User.Role.ADMIN)
        self.uorm = User.objects.create_user(cif_number="MFA002", password=self.PASSWORD, email="mfa2@example.invalid",
                                             first_name="U", company=company, department=department)

    def _login(self, cif):
        return self.client.post("/", {"cif_number": cif, "password": self.PASSWORD})

    def _code(self, device, offset=0):
        from django_otp.oath import totp
        return f"{totp(device.bin_key) + offset:06d}"[-6:]

    def _enroll(self):
        from django_otp.plugins.otp_totp.models import TOTPDevice
        self._login("MFA001")
        self.client.get("/account/mfa/setup/")
        device = TOTPDevice.objects.get(user=self.admin)
        self.used_code = self._code(device)
        self.client.post("/account/mfa/setup/", {"token": self.used_code})
        device.refresh_from_db()
        return device

    def test_admin_is_sent_to_setup_and_cannot_skip_it(self):
        self._login("MFA001")
        for url in ["/dashboard/", "/users/", "/audit/", "/documents/"]:
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), "/account/mfa/setup/", fetch_redirect_response=False)
        page = self.client.get("/account/mfa/setup/")
        self.assertContains(page, "data:image/svg+xml;base64,")  # QR code (allowed by the CSP img-src data:)

    def test_enrollment_with_wrong_then_right_code(self):
        from audit.models import AuditEvent
        from django_otp.plugins.otp_totp.models import TOTPDevice
        self._login("MFA001")
        self.client.get("/account/mfa/setup/")
        device = TOTPDevice.objects.get(user=self.admin)
        wrong = "000000" if self._code(device) != "000000" else "111111"
        self.assertContains(self.client.post("/account/mfa/setup/", {"token": wrong}), "not correct")
        # Immediately retrying is throttled (django-otp); simulate the delay passing.
        self.assertContains(self.client.post("/account/mfa/setup/", {"token": self._code(device)}), "Too many wrong codes")
        TOTPDevice.objects.filter(pk=device.pk).update(throttling_failure_count=0, throttling_failure_timestamp=None)
        r = self.client.post("/account/mfa/setup/", {"token": self._code(device)})
        self.assertRedirects(r, "/dashboard/", fetch_redirect_response=False)
        device.refresh_from_db()
        self.assertTrue(device.confirmed)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.MFA_ENROLLED, actor=self.admin).exists())
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.MFA_FAILED, actor=self.admin).exists())

    def test_next_sign_in_requires_code(self):
        device = self._enroll()
        self.client.post("/logout/")
        self._login("MFA001")
        self.assertRedirects(self.client.get("/dashboard/"), "/account/mfa/verify/", fetch_redirect_response=False)
        # The exact code already used during setup is refused (replay protection) ...
        self.assertContains(self.client.post("/account/mfa/verify/", {"token": self.used_code}), "not correct")
        # ... so simulate the next 30-second window and clear the throttle.
        from django_otp.plugins.otp_totp.models import TOTPDevice
        TOTPDevice.objects.filter(pk=device.pk).update(last_t=-1, throttling_failure_count=0, throttling_failure_timestamp=None)
        self.assertContains(self.client.post("/account/mfa/verify/", {"token": "abcdef"}), "6-digit code")
        r = self.client.post("/account/mfa/verify/", {"token": self._code(device)})
        self.assertRedirects(r, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/users/").status_code, 200)

    def test_department_users_are_not_asked_for_a_code(self):
        self._login("MFA002")
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)

    def test_mfa_and_forced_password_change_do_not_loop(self):
        User.objects.filter(pk=self.admin.pk).update(must_change_password=True)
        device = self._enroll()
        self.assertTrue(device.confirmed)
        self.assertRedirects(self.client.get("/dashboard/"), "/account/change-password/", fetch_redirect_response=False)

    def test_reset_mfa_command(self):
        import io
        from django.core.management import call_command
        from django_otp.plugins.otp_totp.models import TOTPDevice
        self._enroll()
        call_command("reset_mfa", "MFA001", stdout=io.StringIO())
        self.assertFalse(TOTPDevice.objects.filter(user=self.admin).exists())
        self.client.post("/logout/")
        self._login("MFA001")
        self.assertRedirects(self.client.get("/dashboard/"), "/account/mfa/setup/", fetch_redirect_response=False)

    @_override(PORR_MFA_REQUIRED_ROLES=[])
    def test_can_be_switched_off(self):
        self._login("MFA001")
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)


class PermissionSettingsRequestMemoTests(TestCase):
    """O8: one settings lookup per request, but changes apply from the next request."""

    def setUp(self):
        company = Company.objects.create(code="MEM", name="Memo Co")
        department = Department.objects.create(company=company, code="ME", name="Memo Dept")
        self.hod = User.objects.create_user(cif_number="MEM01", password="Strong-Test-Password-123!", email="mem@example.invalid",
                                            first_name="H", role=User.Role.HOD, company=company, department=department)
        self.client.force_login(self.hod)

    def test_single_lookup_per_request(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from accounts.models import RolePermissionSettings
        RolePermissionSettings.current()
        with CaptureQueriesContext(connection) as q:
            self.assertEqual(self.client.get("/documents/").status_code, 200)
        lookups = [x for x in q.captured_queries if "rolepermissionsettings" in x["sql"].lower()]
        self.assertEqual(len(lookups), 1)

    def test_change_applies_on_next_request(self):
        from accounts.models import RolePermissionSettings
        self.assertEqual(self.client.get("/documents/").status_code, 200)
        settings_obj = RolePermissionSettings.current()
        settings_obj.team_erm_global_read = False
        settings_obj.save()
        self.assertEqual(self.client.get("/documents/").status_code, 403)


class TestEnvironmentIsolationTests(TestCase):
    """Tests must never use the application's shared file cache."""

    def test_tests_use_in_memory_cache(self):
        from django.core.cache import caches
        self.assertEqual(type(caches["default"]).__name__, "LocMemCache")
