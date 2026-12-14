# IDLC PoRR — Security, Performance & Load Assessment

| | |
|---|---|
| **Application** | IDLC Policy Risk Register (PoRR) v1.1.4 — Django 5.2.20, Python 3.12 |
| **Assessment date** | 2026-12-10 |
| **Type** | White-box: full source review + automated scanning + live exploitation tests + profiling + load testing |
| **Target** | Local development install. All dynamic and load tests ran against an **isolated copy** of the project and database; the working `db.sqlite3` was not modified |
| **Related** | [DOCUMENTATION.md](DOCUMENTATION.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [MEMORY.md](MEMORY.md) |

---

## Contents

1. [Executive summary](#1-executive-summary)
2. [Scope and method](#2-scope-and-method)
3. [Security findings](#3-security-findings)
   - 3.1 [Findings overview](#31-findings-overview)
   - 3.2 [High](#32-high)
   - 3.3 [Medium](#33-medium)
   - 3.4 [Low and informational](#34-low-and-informational)
   - 3.5 [Live exploitation test results](#35-live-exploitation-test-results)
   - 3.6 [Controls that work correctly](#36-controls-that-work-correctly)
   - 3.7 [Function-level access review](#37-function-level-access-review)
4. [Performance and load](#4-performance-and-load)
   - 4.1 [Test environment](#41-test-environment)
   - 4.2 [Per-page profiling — how cost grows with data](#42-per-page-profiling--how-cost-grows-with-data)
   - 4.3 [Load test results](#43-load-test-results)
   - 4.4 [Capacity — how much load it can handle](#44-capacity--how-much-load-it-can-handle)
   - 4.5 [Bottleneck analysis](#45-bottleneck-analysis)
5. [Optimisation plan](#5-optimisation-plan)
6. [Remediation roadmap](#6-remediation-roadmap)
7. [Appendix — tools, data and reproduction](#7-appendix--tools-data-and-reproduction)
8. [Remediation status](#8-remediation-status) — **updated 2026-12-10: Phases 0–3 complete**

---

## 1. Executive summary

### Security

**Overall rating: Medium-High risk — not ready for production.** No critical code-injection
flaws were found: the ORM is used throughout, templates auto-escape, CSRF protection is
complete, and department users cannot reach other departments' data. The serious problems are
in **how the system is packaged and configured**, **login protection**, and **integrity of the
approval workflow**, which matters most for a risk-and-compliance register.

| Severity | Count | Most important |
|---|:-:|---|
| Critical | 0 | — |
| High | 4 | Secrets, user data and live sessions shipped in the delivery ZIP · Debug mode on by default · Unlimited password guessing · Approval workflow can be bypassed or altered without trace |
| Medium | 9 | No audit trail · Excel formula injection · Users can file documents under other departments · Unencrypted PDFs · Weak upload checks · Missing HTTPS/cookie hardening · Export/page DoS · Division heads see drafts · Repository hygiene |
| Low / Info | 11 | Crashes on bad URL input, discontinued PDFs still downloadable, inconsistent password policy, and others |

**7 findings were confirmed by live exploitation** against the test copy (see [§3.5](#35-live-exploitation-test-results)).
Dependency audit: **0 known vulnerabilities** in the installed packages.

### Performance and load

**The application does not scale with data.** Most dashboard and report code loads every
document into Python and loops over it, often running extra database queries per row. Nothing
is paginated.

| Data volume | Peak throughput | Comfortable concurrent *active* users | Worst page |
|---|:-:|:-:|---|
| 10 documents (today) | — | fast | ≤ 1.3 s (first request) |
| 1,000 documents | **≈ 6 req/s** | **≈ 10** | Unique-list export 0.9 s, admin register 1.9 MB |
| 5,000 documents | **≈ 3 req/s** | **< 10** (p95 already 6.4 s at 10 users) | Unique-list Excel **19–21 s**, admin register **6–15 s / 9.4 MB**, register PDF **14 s** |

No request failed under any load, but response times became unusable: p95 over 20 s at
50–100 users. The fixes are well understood: aggregate in SQL, prefetch, paginate, move exports to
background jobs, and run multiple worker processes. A proof-of-concept rewrite of one dashboard
counter returned **identical results 7× faster with one query** ([§5](#5-optimisation-plan)).
The full plan should give the system a **10–50× headroom increase**.

---

## 2. Scope and method

| Activity | How | Coverage |
|---|---|---|
| Source code review | Two independent application-security reviews: (a) authentication, authorisation, business logic; (b) input/output handling, files, crypto, configuration, supply chain | All 4 apps, settings, URLs, forms, models, admin, templates, management commands (~4,000 lines Python, ~2,000 lines templates) |
| Automated scanning | `manage.py check --deploy`, `pip-audit` (OSV/PyPI advisories), `bandit` (Python SAST) | Whole project, installed dependency set |
| Live exploitation | 17 scripted attack/verification tests with Django's test client against an isolated copy | Login, IDOR, workflow, CSRF, injection, escalation, headers, cookies |
| Profiling | SQL query count, server time and response size for 21 page/role combinations at 10 / 1,000 / 5,000 documents | All role dashboards, registers, reports, exports |
| Load testing | Locust, mixed role traffic (70% UORM, 10% each Team ERM, BORG/SORG, PoRR Desk), 1–3 s think time, steps of 10/25/50/100 users × 60 s, against **waitress** (production-style WSGI server, 8 threads, `DEBUG=False`) | 1,000 and 5,000 document datasets |
| Optimisation proof | Rewrote one dashboard function as a SQL aggregate and compared results and timing | Admin/company dashboard counter |

**Severity scale:** *High* = exploitable with likely significant confidentiality or integrity
impact, or must be fixed before any shared deployment. *Medium* = real weakness with limited
preconditions or impact. *Low* = defence-in-depth or robustness. CVSS-style reasoning and CWE
references are given per finding.

---

## 3. Security findings

### 3.1 Findings overview

| ID | Title | Severity | CWE | Status |
|---|---|:-:|---|---|
| [SEC-01](#sec-01-secrets-user-data-and-live-sessions-in-the-delivered-package) | Secrets, user data and live sessions in the delivered package | **High** | 798, 312, 359 | Confirmed |
| [SEC-02](#sec-02-configuration-fails-open-debug-and-secret-key) | Configuration fails open (DEBUG, SECRET_KEY) | **High** | 1188, 489, 321 | Confirmed |
| [SEC-03](#sec-03-no-brute-force-protection-on-login) | No brute-force protection on login | **High** | 307 | **Exploited** |
| [SEC-04](#sec-04-approval-workflow-integrity) | Approval workflow integrity (no state guards, approval race, silent edits of approved records) | **High** | 841, 367, 284 | **Exploited** |
| [SEC-05](#sec-05-no-audit-trail-for-critical-actions) | No audit trail for critical actions | Medium | 778 | Confirmed |
| [SEC-06](#sec-06-excel-formula-injection-in-exports) | Excel formula injection in exports | Medium | 1236 | **Exploited** |
| [SEC-07](#sec-07-uorm-can-file-documents-under-other-departments) | UORM can file documents under other departments | Medium | 639, 840 | **Exploited** |
| [SEC-08](#sec-08-attachments-stored-unencrypted-encryption-command-unsafe) | Attachments stored unencrypted; encryption command unsafe | Medium | 311, 459 | Confirmed |
| [SEC-09](#sec-09-weak-pdf-validation-and-no-early-upload-size-limit) | Weak PDF validation, no early upload size limit | Medium | 434, 400 | Confirmed |
| [SEC-10](#sec-10-transport-session-and-header-hardening-missing) | Transport, session and header hardening missing | Medium | 614, 613, 1021 | Confirmed |
| [SEC-11](#sec-11-unbounded-pages-and-exports-denial-of-service) | Unbounded pages and exports (denial of service) | Medium | 400, 770 | **Measured** |
| [SEC-12](#sec-12-borgsorg-can-see-pending-and-rejected-drafts) | BORG/SORG can see pending and rejected drafts | Medium | 863 | **Exploited** |
| [SEC-13](#sec-13-repository-hygiene) | Repository hygiene (uploads not git-ignored, personal remote) | Medium | 538 | Confirmed |
| SEC-14 | Discontinued documents' PDFs still downloadable by UORM | Low | 284 | **Exploited** |
| SEC-15 | Non-numeric URL parameters cause HTTP 500 (debug page while DEBUG on) | Low | 20, 209 | **Exploited** |
| SEC-16 | Team ERM dashboard ignores the global-read switch; deactivating a division via *Edit* leaves its head with access | Low | 863, 613 | Confirmed |
| SEC-17 | PoRR Desk can widen BORG/SORG visibility system-wide with no audit | Low | 269 | Confirmed |
| SEC-18 | Inconsistent password policy (12 at creation, 8 on change); no forced first-login change | Low | 521 | Confirmed |
| SEC-19 | ReportLab markup not escaped in "Generated By" (register PDF) | Low | 116 | Confirmed |
| SEC-20 | Download header sanitiser bug, file-handle leak, non-ASCII filenames | Low | 116, 775 | Confirmed |
| SEC-21 | Dependencies not pinned or hashed; shipped venv broken | Low | 1104 | Confirmed |
| SEC-22 | Authorisation checks default to allow for unknown roles | Info | 276 | Confirmed |
| SEC-23 | Third-party CSS/fonts from CDN without integrity (SRI); inline scripts block a strict CSP | Info | 353 | Confirmed |
| SEC-24 | Unauthorised access to admin pages redirects to login instead of 403 | Info | — | Confirmed |
| SEC-25 | Bandit B406 (`xml.sax.saxutils.escape`) | — | — | **False positive**: escape is used correctly to *sanitise* text |

---

### 3.2 High

#### SEC-01 Secrets, user data and live sessions in the delivered package

| | |
|---|---|
| **Where** | Delivery ZIP `IDLC_PoRR_V.1.-Master-07.zip` → `.env`, `db.sqlite3`, `storage/porr/*`, `.git/`, `.venv/` |
| **Evidence** | `.env` is included, and its `DJANGO_SECRET_KEY` is **identical to `.env.example`** (33 chars, a published placeholder). `db.sqlite3` contains 6 users with real-looking names and email addresses, password hashes for every role including Super Admin, and **5 unexpired sessions** in `django_session`. `storage/` contains 10 unencrypted policy PDFs. The project's own release notes say not to ship `.env`, `db.sqlite3`, `storage` or `.venv` |
| **Impact** | Anyone holding the ZIP can attempt offline cracking of the password hashes (including Super Admin). If this database is ever used on a reachable server, a stolen session key from the file can be replayed as a login cookie without any password. Personal data is exposed |
| **Fix** | 1) Treat all six accounts as compromised: reset every password. 2) `python manage.py clearsessions` and delete all rows in `django_session`. 3) Generate a new secret key (`python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`). 4) Build release ZIPs from `git archive` only. Ship migrations plus `seed_master_data` with synthetic users, never a database |

#### SEC-02 Configuration fails open (DEBUG and SECRET_KEY)

| | |
|---|---|
| **Where** | `porr_project/settings.py:8,10`; `.env` |
| **Evidence** | `DEBUG = os.getenv("DJANGO_DEBUG", "True")…` defaults to **on**. `SECRET_KEY` falls back to a hard-coded string. `check --deploy` reports W009 (weak key) and W018 (DEBUG). Combined with SEC-15, any user can trigger a 500 error and get the full Django debug page: settings, SQL, local variables, file paths |
| **Fix** | ```DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() == "true"``` · ```SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]``` (no fallback) · refuse to start when `not DEBUG` and the key is short or contains "change" · add `manage.py check --deploy --fail-level WARNING` to the release checklist |

#### SEC-03 No brute-force protection on login

| | |
|---|---|
| **Where** | `accounts/views.py:12-19`, `accounts/forms.py:16-26`; also `/admin/login/` |
| **Evidence (live)** | 30 consecutive wrong passwords were all answered normally, and the correct password on attempt 31 logged in (V1). No lockout, delay, CAPTCHA or logging of failures |
| **Impact** | CIF numbers are employee IDs and easy to obtain or guess, and there is no MFA, so online password guessing against every account is unlimited |
| **Fix** | Add `django-axes` (`AXES_FAILURE_LIMIT=5`, `AXES_COOLOFF_TIME=15 min`, lockout by username + IP). Pass `request` to `authenticate()`. Log `user_login_failed`. Plan MFA/SSO (already on the roadmap) |

#### SEC-04 Approval workflow integrity

| | |
|---|---|
| **Where** | `documents/views.py:682-713` (approve/reject), `:612-644` (edit), `:590-593` (admin auto-approve), `:757-774` (discontinue) |
| **Evidence (live)** | A **rejected** document that was never resubmitted was approved directly (V5a). An **approved** document was rejected directly (V5b). Neither view checks the current status or the discontinued flag |
| **Further issues (code)** | **Approval race:** approve uses whatever is stored at POST time, so a UORM can change a pending document after the reviewer opened it and the unreviewed version gets approved. **Silent edits:** PoRR Desk can edit an *approved* document (dates, departments, attachments). Status and reviewer stay unchanged and nothing is logged, so an expired policy can be made "valid" with no trace. **No segregation of duties:** admin-created documents are auto-approved by their creator |
| **Impact** | The register's core promise — "this policy was reviewed and is valid until X" — cannot be trusted |
| **Fix** | Approve/reject: `get_object_or_404(Document, pk=pk, workflow_status="PENDING", is_deleted=False, is_discontinued=False)`. Carry `updated_at` in the review form and approve with `filter(pk=…, updated_at=posted, workflow_status="PENDING").update(…)`; if 0 rows change, tell the reviewer the document changed. Return edited approved documents to `PENDING`, or require a second approver. Forbid approving your own submission. Record before/after values in an audit table (SEC-05) |

---

### 3.3 Medium

#### SEC-05 No audit trail for critical actions
Only division events are logged (`OrganizationAuditEvent`). **Not logged:** document create,
edit, approve, reject, discontinue and restore; attachment upload and download; user creation,
enable and disable; role-permission changes; login, failed login, password change. Restoring a
discontinued document even erases `discontinued_by` (`documents/views.py:766`).
**Fix:** one append-only `AuditEvent` model (actor, action, object, before/after JSON, IP,
timestamp), read-only in admin, written from every state-changing view and from the auth signals.

#### SEC-06 Excel formula injection in exports
Document names and versions are user-entered and written to Excel cells unchanged
(`documents/views.py:350,384`; `dashboard/reporting.py:509-511,1009-1010`).
**Live (V7):** a document named `=HYPERLINK("http://example.invalid/x","Click")` appeared in the
Team ERM export as a **live formula** (`data_type = "f"`). A low-privilege UORM can plant
links or payloads that run when Team ERM or PoRR Desk open the export.
**Fix:** prefix any text starting with `= + - @ \t \r` with `'` in one `xl_safe()` helper used
by every export, and reject such leading characters in `Document.name` / `version_number`.

#### SEC-07 UORM can file documents under other departments
`documents/forms.py:74-78,125-138` — for **Common** documents a UORM may choose any two or more
departments of their company, without including their own.
**Live (V6):** a UORM in *ERM* created a Common document assigned only to *ADMIN* and *AM*.
After approval it appears in those departments' registers, dashboards and expiry alerts.
**Fix:** in `clean()`, require `user.department_id` to be among the selected departments for
UORM, and raise an error instead of silently skipping when their own department is inactive.

#### SEC-08 Attachments stored unencrypted; encryption command unsafe
New uploads are always stored in plaintext (`documents/views.py:600-603, 635-638`), and the key
variable is absent from `.env`. All 10 shipped PDFs are plaintext. The command
`encrypt_existing_attachments` reads the file without closing it, then deletes the plaintext.
On Windows the delete can fail **after** the row is marked encrypted, leaving an orphaned
plaintext copy. There is no verification step and no atomicity.
**Fix:** encrypt on upload in one shared helper. In the command: `with file.open()`, verify the
decrypt round-trip, save inside `transaction.atomic()`, and delete the old file in
`on_commit`. Use `MultiFernet` for key rotation, and fail at startup if `DEBUG` is off and no key
is set.

#### SEC-09 Weak PDF validation and no early upload size limit
Only the `.pdf` suffix and the first 5 bytes (`%PDF-`) are checked (`documents/forms.py:106-111`).
PDFs with JavaScript, `/OpenAction`, `/Launch` or embedded files are accepted, and reviewers
must open them. The 25 MB limit is checked only **after** Django has received and spooled the
whole request.
**Fix:** cap the request body at the web server (IIS `maxAllowedContentLength` ≈ 26 MB). Scan
uploads with PyMuPDF and reject or sanitise active content. Add antivirus scanning
before storage.

#### SEC-10 Transport, session and header hardening missing
`check --deploy` warnings W004, W008, W012 and W016. **Live (V15/V16):** session cookie
`Secure=False` with a **14-day lifetime**. No `Content-Security-Policy` or
`Strict-Transport-Security`. Present: `X-Frame-Options: DENY`, `nosniff`,
`Referrer-Policy: same-origin`, HttpOnly cookies, SameSite=Lax.
**Fix (behind HTTPS):** `SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True`,
`SECURE_SSL_REDIRECT = True`, `SECURE_HSTS_SECONDS = 31536000`,
`SECURE_PROXY_SSL_HEADER`, `CSRF_TRUSTED_ORIGINS`, `SESSION_COOKIE_AGE = 8*3600` (or 30 min idle
with `SESSION_SAVE_EVERY_REQUEST`), `SESSION_EXPIRE_AT_BROWSER_CLOSE = True`. Add a CSP after
moving inline scripts to static files. Add a `LOGGING` configuration.

#### SEC-11 Unbounded pages and exports (denial of service)
No view uses pagination, and every export is generated synchronously inside the request.
PNG export renders the whole PDF to images in memory and stitches them into one bitmap.
**Measured at 5,000 documents:** admin register **9.4 MB HTML / 6–15 s**, Unique List Excel
**19–21 s / 4,291 queries**, register PDF **14 s**. A few authenticated users repeating these
requests occupy every worker thread (see [§4](#4-performance-and-load)).
**Fix:** paginate list views. Cap export size (e.g. 2,000 rows, return 413 above). Move
large exports to a background job with download-when-ready. Throttle exports per user. Close
PyMuPDF documents (`with fitz.open(...)`).

#### SEC-12 BORG/SORG can see pending and rejected drafts
`documents/views.py:89-98` filters the register to approved documents for every role
**except** DIVISION_HEAD, and the BORG/SORG dashboard does the same (`dashboard/views.py:193`).
**Live (V14):** 50 of 50 pending/rejected documents in the test division were visible to the
division head. With *BORG/SORG global read* on, this extends to drafts across all companies.
**Fix:** add the `workflow_status="APPROVED"` filter for DIVISION_HEAD in both places.
*(Earlier project notes rated this High. It is rated Medium here because the exposure is
read-only metadata to an internal role.)*

#### SEC-13 Repository hygiene
`.gitignore` ignores `media/` but uploads live in `storage/`, so **`storage/` is not ignored**
(confirmed with `git check-ignore`). `.venv.from-zip/` is not ignored either. The Git remote
points to a personal GitHub account. Nothing sensitive has been committed yet: history is one
commit containing only `README.md`. But the next `git add .` would publish the policy PDFs.
**Fix:** add `storage/`, `.venv*/`, `*.sqlite3`, `staticfiles/` to `.gitignore`. Add a
pre-commit secret scanner (gitleaks). Move the repository to an IDLC-controlled organisation.

---

### 3.4 Low and informational

| ID | Finding | Where | Fix |
|---|---|---|---|
| SEC-14 | **Live (V4):** a UORM downloaded the PDF of a *discontinued* document (HTTP 200) | `documents/views.py:720-726` | Return 404 to non-admins when `document.is_discontinued` |
| SEC-15 | **Live (V9):** `/users/?company=abc` and `/dashboard/?company=abc` return HTTP 500. Similar unchecked parameters at `reporting.py:147,163,185,963` and `accounts/views.py:64,111`. `"²".isdigit()` passes the existing checks | various | One `parse_ids()` helper (`re.fullmatch(r"\d{1,9}")`), try/except around `parse_date`, or form-based filter validation |
| SEC-16 | Team ERM dashboard shows company-wide counts even when *Team ERM global read* is off. Deactivating a division through **Edit** (not the toggle button) leaves its head active; their next login then fails with HTTP 500 | `dashboard/views.py:275-296`; `organization/forms.py:14`, `views.py:42-58` | Honour the switch; remove `is_active` from the edit form or apply the same deactivation; filter `division__is_active=True` |
| SEC-17 | PoRR Desk can switch on BORG/SORG global read for everyone; only the last editor is stored | `accounts/views.py:148-162` | Restrict to Super Admin; audit each change |
| SEC-18 | Account creation requires 12 characters, but password change and admin allow 8. Admins know the initial password and no change is forced | `accounts/forms.py:30`, `settings.py` validators | `MinimumLengthValidator` `min_length=12`; `must_change_password` flag enforced by middleware |
| SEC-19 | `Paragraph(f"<b>Generated By:</b> {generated_by}")` — user's name not escaped. A `&` or `<` in a name breaks the PDF export (500) | `documents/views.py:521-525` | `escape(generated_by)`; set `reportlab.rl_config.trustedHosts = []` |
| SEC-20 | `.replace("\\\\", "_")` never matches a single backslash; encrypted download reads the file without closing it; non-ASCII names display garbled | `documents/views.py:735-741` | `FileResponse(fh, as_attachment=True, filename=original_name)` inside `with` |
| SEC-21 | `requirements.txt` has lower bounds only, no lock or hashes; the shipped venv lacked `cryptography`/`PyMuPDF`. Current install: **pip-audit — no known vulnerabilities** | `requirements.txt` | `pip-compile --generate-hashes`; `pip-audit` in CI; never ship venvs |
| SEC-22 | `visible_documents()` ends in `return qs`, and `attachment_download` allows any role not explicitly denied, so an unexpected role value would get admin-level read | `documents/views.py:38, 727-729` | Explicit allow-lists; `PermissionDenied` otherwise |
| SEC-23 | Bootstrap CSS and Google Fonts from CDN without `integrity`; inline `<script>` in 9 templates | `templates/base.html:7,10` | Self-host or add SRI; move scripts to static files |
| SEC-24 | `user_passes_test` sends unauthorised users to the login page rather than a 403 (no security impact, confusing) | `accounts/views.py` | `raise PermissionDenied` |

---

### 3.5 Live exploitation test results

Run with Django's test client against the isolated copy (`DEBUG=False`).

| Test | Attack / check | Result | Evidence |
|---|---|:-:|---|
| V1 | 30 wrong passwords, then the right one | ❌ Vulnerable | All 30 answered 200; login succeeded after (302) |
| V2 | User enumeration via login error | ✅ Protected | Same message for unknown and known CIF |
| V3 | UORM downloads another department's PDF (IDOR) | ✅ Protected | 403 |
| V4 | UORM downloads PDF of a discontinued document | ❌ Vulnerable | 200 |
| V5a | Approve a rejected, never-resubmitted document | ❌ Vulnerable | Status became APPROVED |
| V5b | Reject an already approved document | ❌ Vulnerable | Status became REJECTED |
| V6 | UORM files a Common document only under other departments | ❌ Vulnerable | Created with departments ADMIN, AM (own: ERM) |
| V7 | Excel formula in document name | ❌ Vulnerable | Exported cell stored as a live formula |
| V8 | Markup characters in document name → PDF export | ✅ Handled | 200 (names are escaped) |
| V9 | Non-numeric `?company=abc` | ❌ Vulnerable | HTTP 500 on two views |
| V10 | POST without CSRF token | ✅ Protected | 403 |
| V11 | State change via GET | ✅ Protected | 405 |
| V12 | PoRR Desk creates a Super Admin | ✅ Protected | Refused |
| V13 | UORM opens `/users/`, `/approvals/`, `/admin/` | ✅ Protected | 302 / 403 / 302 |
| V14 | BORG/SORG register shows drafts | ❌ Vulnerable | 50 of 50 pending/rejected visible |
| V15 | Session cookie flags | ⚠ Weak | HttpOnly ✔, SameSite=Lax ✔, Secure ✘, 14-day lifetime |
| V16 | Security headers | ⚠ Partial | XFO, nosniff, Referrer-Policy, COOP present; CSP and HSTS absent |

### 3.6 Controls that work correctly

| Area | Control |
|---|---|
| Injection | ORM only. No raw SQL, `.extra()`, `eval`/`exec`, `subprocess` or pickle. Upload paths are server-generated (`porr/<id>/<uuid4>.pdf`), so there is no path traversal |
| XSS | No `|safe`, `mark_safe`, `autoescape off`. JSON endpoint rendered with `textContent`. PDF report text escaped with `xml.sax.saxutils.escape` |
| CSRF | Middleware on, token on every form, no `csrf_exempt`, all state changes POST-only, logout POST-only |
| Session | Session key rotated at login (no fixation). Password change keeps the session (`update_session_auth_hash`). Inactive users rejected |
| Login | No user enumeration (same message; Django's dummy hashing evens out timing). `next` parameter ignored, so no open redirect |
| Authorisation | UORM limited to own department in register, downloads, dashboard, reports and the JSON endpoint. BORG/SORG parameters clamped to their division. PoRR Desk cannot create or toggle admin accounts. No self-deactivation. No role-change screen. App never sets `is_staff` |
| Files | Downloads only through an authenticated view with fixed `application/pdf`, `attachment` disposition and `nosniff`. `MEDIA_URL` not routed |
| Crypto | PBKDF2-SHA256 (1,000,000 iterations), all four password validators. Fernet (authenticated encryption) is the right primitive for attachments |
| Headers | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin` |
| Dependencies | `pip-audit`: no known vulnerabilities in Django 5.2.20, cryptography 51.0.1, Pillow 13.0.0, reportlab 5.1.3, openpyxl 3.1.5, PyMuPDF 2.2 |

### 3.7 Function-level access review

| View | Methods | Role check | Object scope | Status |
|---|---|---|---|:-:|
| `login_view` | GET, POST | — | — | ⚠ SEC-03 |
| `logout_view` | POST | login | self | ✅ |
| `change_password_view` | GET, POST | login | self | ⚠ SEC-18 |
| `create_user_view` | GET, POST | Admin/SA; Admin cannot create admins | global | ✅ |
| `user_list_view` | GET | Admin/SA | global | ⚠ SEC-15 |
| `toggle_user_status` | POST | Admin/SA; not self, not admins (unless SA) | global | ⚠ SEC-05 (no audit) |
| `assign_division_view` | GET, POST | Admin/SA | DIVISION_HEAD users | ✅ audited |
| `role_permission_settings_view` | GET, POST | Admin/SA | global | ⚠ SEC-17 |
| `departments_for_company` | GET | UORM own company; Admin/SA any | company | ✅ |
| `division_list/create/edit/toggle` | GET/POST | Admin/SA | global | ⚠ SEC-16 |
| `document_list` | GET | `visible_documents()` | dept / division / global | ⚠ SEC-12 |
| `document_create` | GET, POST | not HOD/DH | company, departments | ⚠ SEC-07 |
| `document_edit` | GET, POST | submitter (pending/rejected) or admin (any) | own / global | ⚠ SEC-04 |
| `document_review` | GET | Admin/SA | global | ✅ |
| `document_approve` / `document_reject` | POST | Admin/SA | **no state guard** | ❌ SEC-04 |
| `toggle_discontinue` | POST | Admin/SA | no reason, history erased | ⚠ SEC-05 |
| `approval_queue`, `rejected_documents`, `discontinue_list` | GET | Admin/SA | global | ⚠ SEC-11 (no pagination) |
| `attachment_download` | GET | UORM own dept; HOD/DH denied; others allowed | dept | ⚠ SEC-14, SEC-22 |
| `document_register_export_excel/pdf` | GET | HOD + switch | approved | ⚠ SEC-06, SEC-19 |
| `dashboard` | GET | per role | per role | ⚠ SEC-12, SEC-16, SEC-15 |
| `report_download` | GET | all except HOD | clamped for UORM/DH | ⚠ SEC-06, SEC-11 |
| `unique_document_list` | GET | all except UORM; switches | clamped | ⚠ SEC-06, SEC-11 |
| `dismiss_expiry_notification` | POST | recipient only | self | ✅ |
| `/admin/` | — | `is_staff` (Super Admin only) | — | ⚠ SEC-03 |

---

## 4. Performance and load

### 4.1 Test environment

| Item | Value |
|---|---|
| Hardware | Intel Core i5-13450HX (10 cores / 16 threads), 31.7 GB RAM, NVMe SSD |
| Server | waitress (production-style WSGI), 1 process, 8 threads, `DEBUG=False` |
| Database | SQLite (as configured for development) |
| Load generator | Locust, same machine, 1–3 s think time per user, mixed roles: 70% UORM, 10% Team ERM, 10% BORG/SORG, 10% PoRR Desk |
| Data | Shipped data plus synthetic documents: 1,000 and 5,000 documents (85% approved; 25% Common with 2–4 departments; mixed validity), 65 users |

### 4.2 Per-page profiling — how cost grows with data

Server time and SQL queries for a single request, measured in-process.

| Page (role) | 10 docs | 1,000 docs | 5,000 docs | Growth driver |
|---|---|---|---|---|
| UORM dashboard | 49 q · 1.3 s ¹ | 50 q · 0.1 s | 50 q · 0.2 s | 5 count queries × 7 types (fixed) |
| UORM register | 9 q · 47 ms | 9 q · 11 ms | 9 q · 23 ms | ✅ scales well |
| Team ERM register (HTML) | 13 q · 29 ms · 43 KB | 13 q · 0.19 s · 829 KB | 13 q · **1.1 s · 3.9 MB** | No pagination |
| Team ERM register → Excel | 83 ms | 0.7 s | **3.9 s** | Whole register in one request |
| Team ERM register → PDF | 0.5 s | 2.2 s | **13.8 s** | Whole register rendered |
| Unique Document List (HTML) | 15 q | 865 q · 0.5 s | **4,291 q · 3.1 s** | N+1: query per document |
| Unique Document List → Excel | 13 q | 863 q · 0.9 s | **4,291 q · 19–21 s** | N+1 + export |
| BORG/SORG dashboard | 24 q | 368 q · 0.3 s | **1,714 q · 1.8 s** | N+1 per document and department |
| BORG/SORG report | 14 q | 165 q · 0.1 s | 748 q · 0.7 s | N+1 |
| Admin dashboard | 14 q · 37 ms | 16 q · 0.2 s | 16 q · **4.1 s** | Python loop over every document |
| Admin company dashboard | 211 q · 0.1 s | 213 q · 0.3 s | 213 q · **4.7 s** | 5 queries × 39 departments + Python loop |
| Admin register (HTML) | 10 q · 46 KB | 10 q · 1.9 MB | 10 q · **6–15 s · 9.4 MB** | No pagination; one row per assignment |
| Admin report (HTML) | 20 q | 216 q · 0.2 s | **1,087 q · 3.5 s** | N+1 |
| Admin report → PDF | 16 q | 212 q · 0.7 s | **1,084 q · 9.8–11.7 s** | N+1 + PDF build |
| Approval queue | 8 q | 8 q · 29 ms | 8 q · 0.7 s | No pagination |
| User list | 7 q | 7 q | 7 q · 0.2–0.6 s | ✅ |
| Login (password check) | — | — | **0.8 s CPU** | PBKDF2 1,000,000 iterations (by design) |

¹ First request after start-up, which includes one-time import and warm-up cost.

### 4.3 Load test results

**Aggregated, 60 s per step:**

| Users | 1,000 docs: req/s | median | p95 | p99 | 5,000 docs: req/s | median | p95 | p99 | Failures |
|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| 10 | 3.4 | **0.27 s** | 4.5 s | 12 s | 2.6 | 1.1 s | 6.4 s | 15 s | 0 |
| 25 | 5.9 | 1.9 s | 6.1 s | 13 s | 2.8 | 5.6 s | 16 s | 47 s | 0 |
| 50 | **6.2** | 6.1 s | 10 s | 13 s | 2.5 | 8.6 s | 34 s | 39 s | 0 |
| 100 | 5.7 | 9.7 s | 23 s | 27 s | **3.0** | 21 s | 30 s | 32 s | 0 |

At 100 users waitress logged *"total open connections reached the connection limit"* and
queued up to 90 requests.

**Per endpoint, median / p95 (ms), 1,000 documents:**

| Endpoint | 10 users | 25 users | 50 users |
|---|---|---|---|
| UORM register | 100 / 480 | 1,600 / 3,400 | 6,100 / 8,500 |
| UORM dashboard | 270 / 1,300 | 1,900 / 3,700 | 6,300 / 8,800 |
| Team ERM register | 930 / 3,000 | 22,000 / 26,921 | 11,000 / 20,000 |
| BORG/SORG dashboard | 1,400 / 2,354 | 7,000 / 12,729 | 11,000 / 13,933 |
| Admin dashboard | 720 / 1,900 | 2,500 / 5,900 | 8,100 / 12,000 |
| Admin company dashboard | 1,400 / 1,570 | 3,900 / 7,396 | 11,000 / 12,000 |
| POST login | 3,500 / 4,484 | 3,700 / 6,300 | 5,300 / 9,900 |

Throughput **plateaus at ~6 req/s (1,000 docs) and ~3 req/s (5,000 docs)** regardless of the
number of users. The server is saturated: extra users only add queueing delay.

### 4.4 Capacity — how much load it can handle

| Scenario | Current code, 1 waitress process |
|---|---|
| Max sustained throughput | ≈ 6 req/s at 1,000 docs; ≈ 3 req/s at 5,000 docs |
| Concurrent **actively clicking** users with acceptable response (median < 1 s) | ≈ **10** at 1,000 docs; **under 10** at 5,000 docs |
| Logged-in staff reading normally (≈ 1 request per 15–30 s each) *(estimate)* | ≈ 60–120 at 1,000 docs, *if* no one runs heavy exports or admin dashboards at the same time |
| Effect of one heavy export (5,000 docs) | Holds 1 of 8 threads for 10–21 s; 8 such requests stall the whole site |
| Failure mode | Never errors; response time grows without limit. Connections are refused after ~100 queued |

**Verdict:** adequate for a pilot with a handful of departments and today's data volume.
**Not adequate** for group-wide rollout (4 companies, 59 departments) once the register
reaches thousands of document-department rows, or for month-end reporting peaks.

### 4.5 Bottleneck analysis

| # | Bottleneck | Evidence | Share of problem |
|---|---|---|---|
| B1 | **Python-side aggregation**: dashboards load every document and count in Python (`_assignment_status_counts`, `dashboard/views.py:38-67`) | Admin dashboard: 16 queries but 4.1 s at 5,000 docs | Very high |
| B2 | **N+1 queries**: `doc.departments.filter(...)` per row bypasses prefetch (`reporting.py:202-217, 976-981`; BORG/SORG dashboard `views.py:213-249`) | 4,291 queries for the Unique List; 1,714 for the BORG/SORG dashboard | Very high |
| B3 | **No pagination**: registers render every row | 9.4 MB admin register, 3.9 MB Team ERM register | High |
| B4 | **Synchronous exports**: Excel/PDF/PNG built inside the request, whole dataset in memory | 10–21 s per export | High |
| B5 | **One Python process**: waitress threads share one interpreter (GIL), so CPU-bound pages serialise; 8 threads → at most ~1 CPU core of Python work | Throughput flat at 3–6 req/s on a 16-thread CPU | High |
| B6 | **SQLite**: single-writer database file; fine for development only | Not the top limit in these read-heavy tests, but blocks writes under concurrency | Medium (production) |
| B7 | **Per-category / per-department count loops**: `_status_counts` × 7 types, `_department_summary` × 39 departments | 49–50 queries (UORM), 211–213 (company dashboard) | Medium |
| B8 | **Per-request overhead**: 1–2 context-processor queries on every page; `RolePermissionSettings.current()` (`get_or_create`) up to ~4 times per register request | Constant cost on every request | Low |
| B9 | **Login cost**: PBKDF2 1M iterations ≈ 0.8 s CPU | 2.5–3.5 s median login under load | Low (intentional; mitigate with longer sessions and SSO) |
| B10 | **Missing indexes for report filters**: no index on `approval_date`, `document_type`, `is_discontinued` combinations | Grows with data | Low-Medium |

---

## 5. Optimisation plan

### 5.1 Proof of concept — aggregate in SQL

The admin/company dashboard counter, rewritten as a single aggregate query over the
document-department table, produced **identical results** for all four companies and ran
**~7–8× faster at 1,000 documents** (44–51 ms → 6–7 ms, 2 queries → 1). The gap widens with
data, because the original grows linearly in Python while the database aggregate does not.

```python
# dashboard/views.py — replacement for _assignment_status_counts (per company)
from django.db.models import Count, Q

def assignment_status_counts(company, department_ids=None):
    today = timezone.localdate()
    rows = DocumentDepartment.objects.filter(
        document__company=company, document__is_deleted=False, document__is_discontinued=False)
    if department_ids is not None:
        rows = rows.filter(department_id__in=department_ids)
    approved, na = Q(document__workflow_status="APPROVED"), Q(document__validity_mode="NA")
    return rows.aggregate(
        total=Count("id"),
        valid=Count("id", filter=approved & ~na & Q(document__validity_date__gte=today)),
        expired=Count("id", filter=approved & ~na & Q(document__validity_date__lt=today)),
        na=Count("id", filter=approved & na),
        not_set=Count("id", filter=approved & ~na & Q(document__validity_date__isnull=True)),
    )
```

(Documents with no department need one extra `count()` to keep the existing "count once" rule.)

### 5.2 Optimisation backlog

| # | Change | Where | Expected gain | Effort |
|---|---|---|---|:-:|
| O1 | Replace Python counting loops with `aggregate()` / `annotate()` + conditional `Count` (as above); group by `document_type` and `department` in **one** query instead of one per type or department | `dashboard/views.py` `_status_counts`, `_assignment_*`, `_category_summary`, `_department_summary` | Dashboards: 4.7 s → < 0.2 s at 5,000 docs; 211 → ~3 queries | M |
| O2 | Remove N+1: `Prefetch("departments", queryset=Department.objects.filter(is_active=True).order_by("name"), to_attr="active_departments")` and filter in Python on the prefetched list | `reporting.py:202-217, 976-981`; BORG/SORG dashboard | Unique List 4,291 → ~3 queries; reports 1,087 → ~5 | S |
| O3 | Paginate registers, queues and lists (`Paginator`, 50–100 rows) with server-side filtering | `documents/views.py` list views; templates | Admin register 9.4 MB / 6–15 s → ~100 KB / < 0.2 s | M |
| O4 | Background exports: queue the Excel/PDF/PNG job, notify when ready; cap rows; stream Excel (`openpyxl` write-only mode) | `reporting.py`, `documents/views.py` exports | Requests never blocked for 10–20 s; memory bounded | M-L |
| O5 | Multiple worker processes: on Windows, run 3–4 waitress instances behind IIS ARR / a reverse proxy, or move to a Linux host with gunicorn (`workers = 2×cores+1`) | Deployment | Throughput scales ~linearly with processes (GIL limit removed) | M |
| O6 | MySQL for production (already supported via `DB_ENGINE=mysql`) with `CONN_MAX_AGE` | `.env` | Concurrent writes; better large-table plans | S |
| O7 | Cache expensive read-only aggregates (dashboard cards, category summaries) for 1–5 min, keyed by role scope, invalidated on approve/edit | dashboards | Most dashboard hits served in < 20 ms | S-M |
| O8 | Cache `RolePermissionSettings` per request (or 60 s); compute the notification count once per request | `accounts/models.py`, context processors | −2 to −5 queries on every page | S |
| O9 | Indexes: `(company, is_deleted, is_discontinued, workflow_status)`, `(document_type)`, `(approval_date)`, `DocumentDepartment(department, document)` | `documents/models.py` + migration | Faster filtered reports at scale | S |
| O10 | Single validity computation with `timezone.localdate()` shared by models, dashboards and reports; annotate status in SQL with `Case/When` | `documents/models.py`, `reporting.py` | Consistent numbers across screens (also fixes a known issue) | S |
| O11 | Longer, sliding sessions after SSO/MFA to reduce repeated logins (each costs 0.8 s CPU) | settings | Fewer CPU-heavy logins at peak | S |
| O12 | Serve static files from IIS / `collectstatic` with long cache headers | deployment | Removes static load from Python | S |

**Projected capacity after O1–O5** (estimate from the measurements above): typical pages
drop from 0.3–5 s to 20–200 ms with a fixed query count. Running 4 worker processes multiplies
throughput. Expect **~100–200 req/s on this hardware**, roughly **20–50× today's ceiling**, enough
for group-wide use with thousands of logged-in staff. Re-run the load test after each step
to confirm.

---

## 6. Remediation roadmap

| Phase | When | Items |
|---|---|---|
| **0 — Immediately** (before sharing the ZIP or any deployment) | Now | SEC-01 (rotate passwords, clear sessions, new secret key, stop shipping DB/.env/storage) · SEC-02 (DEBUG off by default, no key fallback) · SEC-13 (`.gitignore` `storage/`) — **2026-12-10: done except password rotation (awaiting owner) and release packaging** |
| **1 — Before pilot users** | 1–2 weeks | SEC-03 (login lockout) · SEC-04 (state guards, optimistic lock, re-approval after edit) · SEC-07 · SEC-12 · SEC-14 · SEC-15 · SEC-06 (`xl_safe`) · O2 (N+1) · O3 (pagination) — **2026-12-10: done** |
| **2 — Before production** | 1–2 months | SEC-05 (audit log) · SEC-08 (encrypt on upload) · SEC-09 (upload limits, PDF scanning) · SEC-10 (HTTPS, cookies, HSTS, CSP, session timeout, logging) · SEC-11 / O4 (background exports, caps) · O1 (SQL aggregation) · O5–O6 (multi-process, MySQL) · SEC-16–SEC-21 · `check --deploy` clean · fix the 4 stale tests and add permission/workflow tests · VAPT — **2026-12-10: done (HTTPS switch-on, MySQL install and VAPT need IT)** |
| **3 — Hardening and scale** | Ongoing | MFA/SSO · O7–O12 · CSP without inline scripts · dependency lock with hashes and `pip-audit` in CI · periodic load test — **2026-12-10: done (SSO needs IDLC's identity provider)** |

---

## 7. Appendix — tools, data and reproduction

### Tools

| Tool | Version / note |
|---|---|
| Django system check | `manage.py check --deploy` (Django 5.2.20) |
| pip-audit | latest via `uvx`, PyPI/OSV advisory data, run on the frozen dependency set |
| Bandit | latest via `uvx`; app code only (migrations/tests excluded) |
| Locust | latest via `uvx`, headless, CSV output |
| waitress | latest from PyPI, `--threads=8` |
| Test client | `django.test.Client` with `CaptureQueriesContext` |

### Raw results

| Item | Value |
|---|---|
| `check --deploy` (shipped `.env`) | 6 warnings: W004, W008, W009, W012, W016, W018 |
| `check --deploy` (`DEBUG=False`) | 5 warnings: W004, W008, W009, W012, W016 |
| pip-audit | No known vulnerabilities (26 packages) |
| Bandit | 2 × B406 low — false positives (`xml.sax.saxutils.escape` used to sanitise text) |
| Dynamic tests | 17 run: 8 vulnerable, 2 weak/partial, 7 protected |

### Reproducing

The test scripts are in the session scratchpad, which is temporary. Move them into a
`loadtest/` folder in the repository if they should be kept:

| Script | Purpose |
|---|---|
| `tools/lt_seed.py` | Sets known passwords on the **copy** and generates N synthetic documents (`LT_TARGET_DOCS`) |
| `tools/lt_profile.py` | Per-page query count, time and size by role |
| `tools/lt_verify.py`, `tools/lt_extra.py` | Live security verification tests V1–V16 |
| `tools/locustfile.py` | Mixed-role load scenario |
| `tools/lt_optbench.py` | Original vs SQL-aggregate dashboard counter |

```powershell
# On a COPY of the project, never the real database
.\.venv\Scripts\waitress-serve.exe --threads=8 --listen=127.0.0.1:8100 porr_project.wsgi:application
uvx locust -f locustfile.py --host http://127.0.0.1:8100 --headless -u 25 -r 10 -t 60s --csv out
```

---

## 8. Remediation status

*Updated 2026-12-10 after Phase 0 and Phase 1.* Every fix was verified three ways: automated
tests in the project (69 tests; 25 new), a re-run of the live attack script against the
isolated copy, and — for performance changes — a byte-for-byte comparison of 21 pages before
and after.

### 8.1 Security findings

| ID | Finding | Status | What changed | Verified by |
|---|---|:-:|---|---|
| SEC-01 | Secrets/sessions in delivery | ◐ Partly | New 67-char secret key; 5 shipped sessions deleted; `.gitignore` excludes DB, `.env*`, `storage/`, venvs, backups. **Open:** rotate the 6 account passwords (owner decision); build release ZIPs from Git | `check --deploy` W009 gone; 0 sessions |
| SEC-02 | Config fails open | ✅ Fixed | `DEBUG` defaults to False; app refuses to start without `DJANGO_SECRET_KEY`, or with a weak/placeholder key when DEBUG is off (`settings.py`) | 5 start-up scenarios tested |
| SEC-03 | No brute-force protection | ✅ Fixed | django-axes 9.1: 5 failures per CIF + IP → 15-minute lock (HTTP 429 page); reset on success; `axes_reset_username` to unlock | 4 tests; live: attempt 5 → 429; V1 now protected |
| SEC-04 | Workflow integrity | ✅ Fixed | Approve/reject only from PENDING, not discontinued, and only if unchanged since the review page was opened (optimistic lock); admin edits of approved documents return to PENDING; discontinued documents cannot be edited | 10 tests; V5a/V5b now protected |
| SEC-06 | Excel formula injection | ✅ Fixed | `neutralize_formulas()` stores every formula cell as text before each of the 3 workbook saves | 3 tests (all exports); V7 now protected |
| SEC-07 | UORM files under other depts | ✅ Fixed | Common documents by a UORM must include their own department; inactive own department blocks submission instead of falling back | 4 tests; V6 now protected |
| SEC-11 | Unbounded pages | ◐ Partly | Register, approval queue, rejected, discontinued and Unique List paginated (100 rows). **Open:** background/capped exports | 6 tests; admin register 1.9 MB → 169 KB at 1,000 docs |
| SEC-12 | BORG/SORG sees drafts | ✅ Fixed | Register and dashboard filtered to APPROVED for DIVISION_HEAD | 2 tests; V14: 0 of 26 drafts visible |
| SEC-13 | Repository hygiene | ◐ Partly | `.gitignore` fixed. **Open:** move remote to an IDLC-controlled organisation | `git check-ignore` |
| SEC-14 | Discontinued PDFs downloadable | ✅ Fixed | 404 for UORM on discontinued documents | 5 tests; V4 now protected |
| SEC-15 | Bad URL values → 500 | ✅ Fixed | `porr_project/input_validation.py` (`clean_id`, `clean_ids`, `clean_date`) used by every view and form that parses IDs/dates | 224-request test (4 roles × 7 bad values × 8 pages); V9 now handled |
| SEC-22 | Default-allow for unknown roles | ✅ Fixed (downloads) | `attachment_download` uses an explicit allow-list | test with an unknown role → 403 |
| SEC-05, 08, 09, 10, 16–21, 23, 24 | — | ⏳ Open | Phase 2 / 3 | — |

### 8.2 Live attack re-run (after Phase 1)

| Test | Before | After |
|---|:-:|:-:|
| V1 Brute force | ❌ | ✅ locked at attempt 5 |
| V2 User enumeration | ✅ | ✅ (lockout also applies to non-existent CIFs, so it reveals nothing) |
| V3 IDOR download | ✅ | ✅ |
| V4 Discontinued PDF | ❌ | ✅ 404 |
| V5a / V5b Workflow bypass | ❌ / ❌ | ✅ / ✅ |
| V6 Foreign-department filing | ❌ | ✅ refused with form error |
| V7 Excel formula | ❌ | ✅ stored as text |
| V9 Bad parameters | ❌ 500 | ✅ 200 |
| V10–V13 CSRF, GET, escalation, admin pages | ✅ | ✅ |
| V14 BORG/SORG drafts | ❌ | ✅ |
| V15 Cookie flags / V16 headers | ⚠ | ⚠ (needs HTTPS — Phase 2) |

### 8.3 Performance changes (O2 + O3)

| Page (1,000 documents) | Queries before → after | Output |
|---|---|:-:|
| Unique Document List (HTML / Excel) | 866 → 9 / 862 → 5 | identical |
| BORG/SORG dashboard | 332 → 13 | identical |
| Admin reports (HTML / Excel / PDF) | 214 → 13 / 210 → 9 / 210 → 9 | identical |
| BORG/SORG reports | 165 → 13 | identical |
| **21 pages total** | **5,759 → 457 (−92%)** | **21/21 identical** |
| Admin company dashboard, UORM dashboard | 213, 50 (unchanged) | needs O1 (SQL aggregation, Phase 2) |

| Page (1,000 documents) | Before | After pagination |
|---|---|---|
| Admin register | 1,910 KB · 390 ms | 169 KB · 120 ms |
| Team ERM register | 828 KB · 209 ms | 95 KB · 114 ms |
| Unique Document List | 428 KB · 165 ms | 65 KB · 112 ms |

A regression test (`QueryCountDoesNotGrowWithDocumentsTests`) now fails if these pages start
issuing per-document queries again.

### 8.4 Phase 2 (before production) — completed 2026-12-10

| ID | Finding | Status | What changed |
|---|---|:-:|---|
| SEC-05 | No audit trail | ✅ Fixed | New `audit` app: append-only `AuditEvent` (sign-in/out, failed sign-in, password change, user create/activate/deactivate, permission changes with before/after, division changes, document create/edit with field diff, approve, reject, discontinue/reinstate, PDF upload/download). In-app **Audit Log** page with filters. Protected by the model, Django admin (read-only) **and database triggers** (UPDATE/DELETE refused on SQLite and MySQL) |
| SEC-08 | Plaintext PDFs | ✅ Fixed | Uploads encrypted on save with `MultiFernet` (key rotation via `rotate_attachment_keys`); safe `encrypt_existing_attachments` (verify, atomic, `--dry-run`); production refuses to start without a key |
| SEC-09 | Weak upload checks | ✅ Fixed | 413 before reading oversized requests; byte-counting upload handler; max 2 files/request; PDFs parsed with PyMuPDF and rejected for JavaScript, launch actions, embedded files, rich media, XFA, submit/import actions, or password protection (10/10 real PDFs pass) |
| SEC-10 | Transport/session | ✅ Fixed | 30-minute idle timeout, session ends on browser close; `DJANGO_HTTPS=True` enables SSL redirect, secure cookies, HSTS (deploy check → only W005/W021 remain, IT decisions); security logging to `logs/porr.log`. CSP → Phase 3 |
| SEC-11 | Unbounded exports | ✅ Fixed | Row caps per format (Excel 20,000 · PDF 3,000 · PNG 200) and 10 exports/user/minute, configurable; PyMuPDF documents closed |
| SEC-16 | Scope gaps | ✅ Fixed | Team ERM dashboard honours global-read switch; division deactivation via Edit disables heads; inactive-division head reactivation gives a message, not a 500 |
| SEC-18 | Password policy | ✅ Fixed | 12-character minimum everywhere; new accounts must change the admin-set password at first sign-in |
| SEC-19 | ReportLab markup | ✅ Fixed | Name escaped; ReportLab may not fetch any URL or file |
| SEC-20 | Download header | ✅ Fixed | `FileResponse(as_attachment, filename)` — RFC 6266 names, no handle leak |
| SEC-21 | Dependency pinning | ✅ Fixed | `requirements.lock` — 28 packages with hashes; pip-audit clean |
| SEC-22 / SEC-24 | Default-allow / login redirect | ✅ Fixed | Explicit role allow-lists; `admin_required` returns 403 |
| SEC-17 | Admin can widen permissions | ◐ Audited | Every change is in the audit log; restricting to Super Admin left to the owner |
| O1 / O10 | Dashboard aggregation, dates | ✅ Fixed | SQL aggregation (21/21 pages identical); `timezone.localdate()` everywhere |
| O5 / O6 | Multi-process, MySQL | ✅ Ready | `deploy/` kit: waitress launcher, Task Scheduler workers, IIS/ARR template, MySQL accounts script, guide |
| Tests | 4 stale tests | ✅ Fixed | **112 tests, all passing** |

### 8.5 Load test after Phases 1–2 (5,000 documents, one waitress process, 8 threads)

| Users | Before: req/s · median · p95 | After: req/s · median · p95 |
|---|---|---|
| 10 | 2.6 · 1,100 ms · 6,400 ms | **5.0 · 68 ms · 680 ms** |
| 25 | 2.8 · 5,600 ms · 16,000 ms | **11.1 · 240 ms · 1,400 ms** |
| 50 | 2.5 · 8,600 ms · 34,000 ms | **12.3 · 2,200 ms · 3,800 ms** |
| 100 | 3.0 · 21,000 ms · 30,000 ms | **13.6 · 5,900 ms · 7,600 ms** |

Single pages at 5,000 documents: admin dashboard 4,082 → **44 ms**; company dashboard 4,669 → **45 ms**;
admin register 6–15 s → **0.5 s**; Unique List 3.1 → **0.37 s**. Capacity per process went from
under 10 to about **25 actively-clicking users** with sub-second median response. With the
4-worker production layout, roughly 4× that again *(estimate — not measurable without a load balancer here)*.

### 8.6 Phase 3 (hardening and scale) — completed 2026-12-10

| Item | Status | What changed |
|---|:-:|---|
| F9 Atomic saves | ✅ | Document create/edit wrapped in one transaction; files written before a failure are deleted (tested with an injected mid-save failure) |
| F10 Attachment removal | ✅ | "Remove" per existing PDF on edit; limits apply after removal; files deleted after commit; audited |
| F4 Expiry notifications | ✅ | 30-day / 7-day / expired stages with date windows (missed runs catch up), one per stage, optional summary email via SMTP; `--dry-run` |
| SEC-23 + CSP | ✅ | Bootstrap (verified against its published SRI hash) and Inter font self-hosted; 9 inline scripts moved to `static/js`; inline handlers replaced by `data-*`; strict `Content-Security-Policy` + `Permissions-Policy`. Browser test: 10 pages, 0 violations; regression test scans all templates |
| MFA | ✅ | django-otp TOTP for PoRR Desk / Super Admin (configurable roles): QR setup, code at each sign-in, throttling + replay protection, audited, `reset_mfa` command |
| O8 / O9 | ✅ | Permission settings looked up once per request; 3 new indexes for register/report filters |
| CI | ✅ | GitHub Actions: hash-verified install, `check --deploy`, migrations check, tests, pip-audit, Bandit |
| Load-test kit | ✅ | `loadtest/` with guide, copy-only guard and reference results |
| Final verification | ✅ | **135/135 tests** (stable across repeated runs); live attack re-run: every targeted issue protected; 25-user load sanity at 5,000 docs: 11.2 req/s, median 240 ms, 0 failures (no regression) |

**Still requires IDLC (not code):** TLS certificate and `DJANGO_HTTPS=True` (turns V15/V16 fully green),
IIS/ARR and MySQL installation (guide in `deploy/`), SMTP details for email, SSO with IDLC's identity
provider (MFA covers privileged roles until then), owner decisions (counting rule F3, segregation of
duties, SEC-17), password rotation (owner), external VAPT.
