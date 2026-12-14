"""Single source of truth for the PoRR status report (docs/status/PoRR_Status_Report.pdf).

HOW TO UPDATE (after every fix or new development):
  1. Add / update the item in FINDINGS, FEATURES, OPEN_ITEMS or the metric tables below.
  2. Add a row at the TOP of REVISIONS describing what changed.
  3. Rebuild:  .venv\\Scripts\\python.exe docs\\status\\build_status_pdf.py
Keep text plain ASCII plus the em dash; the PDF uses standard fonts.
"""

REPORT_TITLE = "IDLC PoRR - Security, Performance & Remediation Status"
PROJECT = "IDLC Policy Risk Register (PoRR) v1.1.4"
PREPARED_FOR = "IDLC project owner, PoRR Desk and IDLC IT"

# Newest first. The first row is the current revision shown on the cover.
REVISIONS = [
    ("1.2", "2026-12-10", "Usability fix: PDFs now open for reading in a new browser tab (built-in PDF reader with its own download and print buttons) instead of always downloading; separate Download link kept; same permissions; viewing audited. Verified in Chrome with a real Bengali PDF; 141/141 tests."),
    ("1.1", "2026-12-10", "Added deployment guide PDF for R's machine (docs/deployment/PoRR_Deployment_Guide.pdf) and a clean handover package builder (deploy/build_handover_package.py); full install dry run from the package passed (135/135 tests). Database status stated: SQLite verified, MySQL untested, PostgreSQL not yet supported."),
    ("1.0", "2026-12-10", "First status report: Phase 0-3 remediation complete; before/after for every finding, "
                          "performance and load results, open items."),
]

# ---------------------------------------------------------------- headline KPIs
KPIS = [
    # (label, before, now)
    ("Security findings fixed", "0 of 25", "21 of 25 (+2 partly)"),
    ("Live attack tests blocked", "7 of 17", "15 of 17 (2 need HTTPS)"),
    ("Automated tests passing", "27 of 31", "141 of 141"),
    ("Throughput, 5,000 docs (1 process)", "3.0 req/s", "13.6 req/s"),
    ("Median response, 10 users", "1,100 ms", "68 ms"),
    ("Admin dashboard, 5,000 docs", "4,082 ms", "44 ms"),
]

PHASES = [
    # (phase, scope, items, status, date)
    ("Phase 0", "Immediately - secrets and configuration", "4 code fixes", "DONE", "2026-12-10"),
    ("Phase 1", "Before pilot users - access control, workflow, performance", "9 of 9", "DONE", "2026-12-10"),
    ("Phase 2", "Before production - audit, encryption, uploads, sessions, deployment", "9 of 9", "DONE", "2026-12-10"),
    ("Phase 3", "Hardening and scale - MFA, CSP, notifications, CI", "7 of 7", "DONE", "2026-12-10"),
]

# ---------------------------------------------------------------- security findings
# status: FIXED | PARTIAL | OPEN | DECISION (owner) | IT (needs IDLC IT)
FINDINGS = [
    # (id, title, severity, before, after, status, verified_by)
    ("SEC-01", "Secrets, user data and live sessions in the delivery ZIP", "High",
     "ZIP shipped .env with the example SECRET_KEY, DB with password hashes and 5 valid sessions, unencrypted PDFs",
     "New 67-char secret key; 5 sessions deleted; .gitignore excludes DB, .env, storage, venvs, backups; release ZIPs to be built from Git",
     "PARTIAL", "check --deploy; session count 0. Password rotation is the owner's task"),
    ("SEC-02", "Configuration failed open (DEBUG, SECRET_KEY)", "High",
     "DEBUG on by default; hard-coded fallback secret key",
     "DEBUG off by default; app refuses to start without a strong key or without the PDF encryption key in production",
     "FIXED", "5 start-up scenarios"),
    ("SEC-03", "No protection against password guessing", "High",
     "Unlimited login attempts (30 wrong, then success)",
     "django-axes: 5 failures per CIF + IP lock sign-in for 15 minutes; admin unlock command",
     "FIXED", "4 tests; live attack V1 blocked at attempt 5"),
    ("SEC-04", "Approval workflow could be bypassed or silently altered", "High",
     "Rejected docs could be approved and approved docs rejected; approved docs edited without trace",
     "Approve/reject only from Pending, unchanged since review (optimistic lock), not discontinued; edits to approved docs need re-approval",
     "FIXED", "10 tests; live attacks V5a/V5b blocked"),
    ("SEC-05", "No audit trail", "Medium",
     "Only division changes were logged",
     "Append-only audit log of sign-ins, users, permissions, documents, uploads/downloads, MFA; Audit Log page; database triggers block changes",
     "FIXED", "14 tests; triggers verified on the real DB"),
    ("SEC-06", "Excel formula injection in exports", "Medium",
     "Document names starting with '=' became live formulas",
     "Every Excel export stores formulas as plain text",
     "FIXED", "3 tests (all exports); live attack V7 blocked"),
    ("SEC-07", "Users could file documents under other departments", "Medium",
     "A UORM could assign a Common document only to other units",
     "UORM Common documents must include their own department",
     "FIXED", "4 tests; live attack V6 blocked"),
    ("SEC-08", "PDFs stored unencrypted", "Medium",
     "New uploads always plaintext; unsafe manual encryption command",
     "Encrypted on upload (Fernet, key rotation); safe encrypt command with dry run",
     "FIXED", "7 tests. 10 existing PDFs: owner to run the encrypt command"),
    ("SEC-09", "Weak upload checks", "Medium",
     "Only file extension and first 5 bytes checked; size checked after full upload",
     "413 before reading oversized uploads; 2-file cap; PDFs with JavaScript, launch actions, embedded files etc. rejected",
     "FIXED", "6 tests; 10/10 real PDFs accepted"),
    ("SEC-10", "Transport and session hardening missing", "Medium",
     "14-day sessions; no HTTPS settings; no security log",
     "30-minute idle timeout, ends on browser close; one-switch HTTPS/HSTS/secure cookies; security log file",
     "FIXED", "tests; HTTPS switch-on needs IDLC IT certificate"),
    ("SEC-11", "Unbounded pages and exports", "Medium",
     "9.4 MB register page; exports up to 21 s with no limit",
     "Pagination (100 rows); export row caps and per-user rate limit",
     "FIXED", "9 tests"),
    ("SEC-12", "Division Heads could see drafts", "Medium",
     "50 of 50 pending/rejected division documents visible",
     "Register and dashboard show approved documents only",
     "FIXED", "2 tests; live attack V14: 0 visible"),
    ("SEC-13", "Repository hygiene", "Medium",
     "Uploaded PDFs folder not git-ignored; personal GitHub remote",
     ".gitignore fixed; CI workflow added",
     "PARTIAL", "git check-ignore. Moving the repository to an IDLC organisation is the owner's call"),
    ("SEC-14", "Discontinued PDFs still downloadable", "Low",
     "UORM could download a discontinued document's PDF",
     "Returns 'not found' for users; admins can still download",
     "FIXED", "5 tests; live attack V4 blocked"),
    ("SEC-15", "Bad URL values crashed pages", "Low",
     "?company=abc caused HTTP 500 (debug page)",
     "Shared safe parser for every ID and date",
     "FIXED", "224-request test"),
    ("SEC-16", "Scope gaps (Team ERM switch, division deactivation)", "Low",
     "Switch ignored on dashboard; deactivating via Edit kept heads active; 500 on re-enable",
     "All three corrected",
     "FIXED", "3 tests"),
    ("SEC-17", "PoRR Desk can widen visibility for everyone", "Low",
     "Changes unaudited",
     "Every change now in the audit log; restricting to Super Admin left to the owner",
     "DECISION", "audit test"),
    ("SEC-18", "Inconsistent password policy", "Low",
     "12 chars at creation, 8 on change; admin-set passwords never changed",
     "12 chars everywhere; new accounts must change the admin-set password at first sign-in",
     "FIXED", "2 tests"),
    ("SEC-19", "PDF markup injection", "Low",
     "User name not escaped in register PDF; PDF library could fetch URLs",
     "Escaped; PDF library may not fetch any URL or file",
     "FIXED", "test"),
    ("SEC-20", "Download header and file-handle issues", "Low",
     "Broken sanitiser; Bengali names garbled; file handle leak",
     "Standard safe download response (RFC 6266 names)",
     "FIXED", "test with a Bengali file name"),
    ("SEC-21", "Dependencies not pinned", "Low",
     "Minimum versions only; shipped venv broken",
     "requirements.lock with hashes (31 packages); pip-audit clean",
     "FIXED", "pip-audit; CI"),
    ("SEC-22", "Unknown roles defaulted to full access", "Info",
     "Visibility and downloads fell through to admin-level access",
     "Explicit role allow-lists",
     "FIXED", "2 tests"),
    ("SEC-23", "Third-party CSS/fonts; inline scripts block a CSP", "Info",
     "Bootstrap and fonts from CDNs; 9 inline scripts; no CSP",
     "Assets self-hosted (verified checksum); scripts moved to files; strict Content-Security-Policy",
     "FIXED", "browser test: 10 pages, 0 violations; template scan test"),
    ("SEC-24", "Admin pages redirected to login instead of 403", "Info",
     "Confusing redirect for signed-in non-admins",
     "Proper 403",
     "FIXED", "test (5 pages)"),
    ("F3", "Dashboards and reports count documents differently", "Medium",
     "Totals differ between screens",
     "Numbers reproduced exactly (now in fast SQL); choosing one rule is a business decision",
     "DECISION", "owner to decide the counting rule"),
]

# ---------------------------------------------------------------- live attack re-run
ATTACKS = [
    # (test, before, after)
    ("V1 Password guessing (30 attempts)", "Vulnerable", "Blocked at attempt 5"),
    ("V2 Account enumeration", "Protected", "Protected"),
    ("V3 Download another department's PDF", "Protected", "Protected"),
    ("V4 Download a discontinued PDF", "Vulnerable", "Blocked (404)"),
    ("V5a Approve a rejected document", "Vulnerable", "Blocked"),
    ("V5b Reject an approved document", "Vulnerable", "Blocked"),
    ("V6 File under other departments", "Vulnerable", "Blocked"),
    ("V7 Excel formula injection", "Vulnerable", "Blocked"),
    ("V8 Markup in names breaks PDF export", "Handled", "Handled"),
    ("V9 Bad URL values", "Vulnerable (500)", "Handled (200)"),
    ("V10-V13 CSRF, GET actions, escalation, admin pages", "Protected", "Protected"),
    ("V14 Division Head sees drafts", "Vulnerable", "Blocked"),
    ("V15 Session cookie", "Weak (14 days)", "Browser session; Secure flag with HTTPS"),
    ("V16 Security headers", "Partial", "CSP added; HSTS with HTTPS"),
]

# ---------------------------------------------------------------- performance
PAGE_TIMINGS = [
    # (page at 5,000 documents, before, after)
    ("Admin dashboard", "4,082 ms", "44 ms"),
    ("Admin company dashboard", "4,669 ms", "45 ms"),
    ("Admin Document Register", "6-15 s / 9.4 MB", "0.5 s / 169 KB"),
    ("Unique Document List", "3,053 ms / 4,291 queries", "372 ms / 9 queries"),
    ("Division Head dashboard", "1,816 ms / 1,714 queries", "182 ms / 13 queries"),
]
LOAD_STEPS = [
    # (users, before req/s, before median ms, before p95 ms, after req/s, after median ms, after p95 ms)
    (10, 2.6, 1100, 6400, 5.0, 68, 680),
    (25, 2.8, 5600, 16000, 11.1, 240, 1400),
    (50, 2.5, 8600, 34000, 12.3, 2200, 3800),
    (100, 3.0, 21000, 30000, 13.6, 5900, 7600),
]
LOAD_NOTE = ("Same machine and method before and after: waitress, 1 process, 8 threads, 5,000 documents, mixed roles. "
             "Production layout with 4 worker processes should give roughly 4x more (estimate).")

# ---------------------------------------------------------------- new capabilities
FEATURES = [
    # (capability, what it gives)
    ("Two-factor sign-in", "Authenticator-app code for PoRR Desk and Super Admin; lost-phone reset command"),
    ("Audit Log", "Permanent record of who did what and when, with filters; cannot be edited or deleted"),
    ("Encrypted PDFs", "PDFs encrypted at rest with key rotation"),
    ("Expiry notifications", "30-day, 7-day and expired reminders; missed days caught up; email when SMTP is set"),
    ("Attachment management", "Remove or replace PDFs on edit; saves are all-or-nothing"),
    ("Read PDFs in the browser", "Click a file name to read it in a new tab; download or print from the PDF reader; a separate Download link remains. Before: every click downloaded the file"),
    ("Upload protection", "Size limits and rejection of PDFs with scripts or embedded files"),
    ("Pagination and fast dashboards", "Large registers split into pages; dashboards computed in the database"),
    ("Content Security Policy", "Browser runs only PoRR's own scripts; no third-party requests"),
    ("Production deployment kit", "waitress workers, IIS reverse proxy, MySQL accounts, Task Scheduler, step-by-step guide"),
    ("Automated checks (CI)", "Tests, deployment check, dependency audit and security scan on every push"),
    ("Load-test kit", "Repeatable performance tests with reference results"),
    ("Documentation", "DOCUMENTATION.md, ARCHITECTURE.md (17 diagrams), MEMORY.md, assessment report"),
    ("Deployment guide (PDF)", "Step-by-step install for R's machine, verified by a full dry run from the handover package"),
    ("Clean handover package", "deploy/build_handover_package.py builds a ZIP without .env, database, PDFs or environments"),
]

# ---------------------------------------------------------------- still open
OPEN_ITEMS = [
    # (item, why, owner)
    ("Reset the 6 development account passwords", "Owner said they will do it", "Owner"),
    ("Encrypt the 10 existing PDFs", "Changes stored files; command ready (dry run first)", "Owner"),
    ("Choose one counting rule (F3)", "Business decision", "Owner"),
    ("Second approver for admin-created documents?", "Segregation of duties decision", "Owner"),
    ("Who may change permission switches (SEC-17)", "Business decision", "Owner"),
    ("Confirm department count (59 or 60)", "Data confirmation", "Owner"),
    ("TLS certificate, then DJANGO_HTTPS=True", "Needs a certificate", "IDLC IT"),
    ("Server, IIS and MySQL setup", "Guide and scripts in deploy/", "IDLC IT"),
    ("SMTP relay for notification emails", "Needs SMTP details", "IDLC IT"),
    ("Single sign-on (SSO)", "Needs IDLC's identity provider", "IDLC IT"),
    ("External penetration test (VAPT)", "Independent test before go-live", "IDLC IT"),
    ("Soft-delete screen", "New feature, not a fix", "Owner's call"),
    ("PostgreSQL support (if R / IDLC use PostgreSQL)", "Not supported yet; DB_ENGINE=postgres silently uses SQLite", "Owner to confirm"),
    ("First real MySQL test run", "MySQL support exists but has never run on a MySQL server", "R / IDLC IT"),
]
