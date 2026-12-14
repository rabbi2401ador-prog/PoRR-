"""Build docs/deployment/PoRR_Deployment_Guide.pdf (deployment guide for R's machine).

    .venv\\Scripts\\python.exe docs\\deployment\\build_deployment_pdf.py

Every command in this guide was executed in a dry run on 2026-12-10: clean handover
package -> fresh folder -> install -> .env -> migrate -> seed -> superuser -> 135 tests
-> runserver -> sign-in -> two-factor setup page -> waitress. Update GUIDE_VERSION and
the text below whenever the deployment steps change.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
                                XPreformatted)

GUIDE_VERSION = "1.1"
GUIDE_DATE = "2026-12-10"
OUTPUT = Path(__file__).resolve().parent / "PoRR_Deployment_Guide.pdf"

RED = colors.HexColor("#D71920")
NAVY = colors.HexColor("#26354D")
INK = colors.HexColor("#202938")
MUTED = colors.HexColor("#697586")
LINE = colors.HexColor("#E3E8F0")
SOFT = colors.HexColor("#F5F7FB")
CODE_BG = colors.HexColor("#1F2937")
GOOD = (colors.HexColor("#E6F4EA"), colors.HexColor("#1E7B34"))
WARN = (colors.HexColor("#FFF4E0"), colors.HexColor("#9A6200"))
BAD = (colors.HexColor("#FDECEC"), colors.HexColor("#B3261E"))

PAGE = A4
MARGIN = 16 * mm
WIDTH = PAGE[0] - 2 * MARGIN
base = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=24, leading=29,
                            textColor=NAVY, alignment=0),
    "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=11, leading=15, textColor=MUTED),
    "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=19,
                         textColor=NAVY, spaceBefore=10, spaceAfter=6),
    "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14,
                         textColor=RED, spaceBefore=8, spaceAfter=3),
    "body": ParagraphStyle("b", parent=base["Normal"], fontSize=9.5, leading=13.2, textColor=INK, spaceAfter=4),
    "cell": ParagraphStyle("c", parent=base["Normal"], fontSize=8.3, leading=10.8, textColor=INK),
    "cellb": ParagraphStyle("cb", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.3, leading=10.8,
                            textColor=INK),
    "head": ParagraphStyle("hd", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.3, leading=10.8,
                           textColor=colors.white),
    "code": ParagraphStyle("code", parent=base["Code"], fontName="Courier", fontSize=8, leading=10.6,
                           textColor=colors.HexColor("#E5E7EB")),
    "muted": ParagraphStyle("m", parent=base["Normal"], fontSize=8, leading=10.5, textColor=MUTED),
}


def esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def para(text, style="body"):
    """Paragraph with light markup: **bold** and `code`."""
    out, bold, code = [], False, False
    for chunk in esc(text).split("**"):
        out.append(chunk)
    text = "".join(f"<b>{c}</b>" if i % 2 else c for i, c in enumerate(esc(text).split("**")))
    parts = text.split("`")
    text = "".join(f'<font name="Courier" color="#B3261E">{c}</font>' if i % 2 else c for i, c in enumerate(parts))
    return Paragraph(text, S[style])


def code(text):
    box = Table([[XPreformatted(esc(text.strip("\n")), S["code"])]], colWidths=[WIDTH])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), CODE_BG), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return KeepTogether([box, Spacer(1, 4)])


def table(header, rows, widths, colour_col=None):
    data = [[Paragraph(esc(h), S["head"]) for h in header]]
    style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 5),
             ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3.5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            if colour_col is not None and c == colour_col and isinstance(value, tuple):
                label, (bg, fg) = value
                cells.append(Paragraph(f'<font color="{fg.hexval()}"><b>{esc(label)}</b></font>', S["cell"]))
                style.append(("BACKGROUND", (c, r), (c, r), bg))
            else:
                cells.append(para(value, "cellb" if c == 0 else "cell"))
        data.append(cells)
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), SOFT))
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def callout(title, text, colours=WARN):
    bg, fg = colours
    box = Table([[Paragraph(f'<font color="{fg.hexval()}"><b>{esc(title)}</b></font>', S["body"])],
                 [para(text)]], colWidths=[WIDTH])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, fg),
                             ("LEFTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 5),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return KeepTogether([box, Spacer(1, 6)])


class NumberedCanvas(rl_canvas.Canvas):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for state in self._saved:
            self.__dict__.update(state)
            w, h = PAGE
            self.setFillColor(RED)
            self.rect(0, h - 6, w, 6, stroke=0, fill=1)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 9 * mm, f"PoRR Deployment Guide v{GUIDE_VERSION} ({GUIDE_DATE})  |  Internal use - IDLC")
            self.drawRightString(w - MARGIN, 9 * mm, f"Page {self._pageNumber} of {len(self._saved)}")
            super().showPage()
        super().save()


def story():
    s = []
    # ------------------------------------------------------------------ cover
    s += [Spacer(1, 4 * mm), Paragraph("PoRR - Deployment Guide", S["title"]),
          Paragraph("IDLC Policy Risk Register v1.1.4 + security &amp; performance remediation (Phases 0-3)", S["sub"]),
          Paragraph(f"For: R (reviewer / installer)  |  Guide version {GUIDE_VERSION}  |  {GUIDE_DATE}", S["sub"]),
          Spacer(1, 5 * mm),
          callout("Tested before writing",
                  "Every command in this guide was run on 2026-12-10 in a dry run: clean handover package, fresh "
                  "folder, Python 3.12 on Windows 11, SQLite. Result: install OK, database created, master data "
                  "loaded, admin created, **all automated tests passed**, the site and the production "
                  "server (waitress) started, and admin sign-in led to two-factor setup.", GOOD),
          Paragraph("Read first: database support in this version", S["h2"]),
          table(["Database", "Status", "Use it for"], [
              ["SQLite (built in)", ("Verified", GOOD), "Review and testing on your machine. Nothing to install."],
              ["MySQL 8", ("Supported, not yet tested on a real MySQL server", WARN),
               "Production target named in the original project. Test before relying on it (section 6)."],
              ["PostgreSQL", ("Not supported yet", BAD),
               "Do not set `DB_ENGINE=postgres`: the app silently falls back to SQLite. Needs a small "
               "adaptation first (section 7)."],
          ], [32 * mm, 52 * mm, WIDTH - 84 * mm], colour_col=1),
          Spacer(1, 4 * mm),
          Paragraph("Contents", S["h2"]),
          para("1. What you receive  |  2. Requirements  |  3. Install on your machine (steps 1-7)  |  "
               "4. What changed for users  |  5. Production-style run  |  6. MySQL  |  7. PostgreSQL  |  "
               "8. Everyday commands  |  9. Troubleshooting  |  10. Further reading"),
          PageBreak()]

    # ------------------------------------------------------------------ 1
    s += [Paragraph("1. What you receive", S["h1"]),
          para("A ZIP named `PoRR_handover_<date>.zip` containing one folder, `PoRR`. The owner builds it with "
               "`python deploy\\build_handover_package.py`, which leaves out everything that is secret, personal "
               "or machine-specific:"),
          table(["Included", "Deliberately NOT included (and why)"], [
              ["All source code, templates, static files, migrations", "`.env` - secrets (keys, passwords)"],
              ["`requirements.lock` - exact package versions with checksums", "`db.sqlite3` - personal data, password hashes, sessions"],
              ["`.env.example` - configuration template", "`storage/` - uploaded policy PDFs"],
              ["`deploy/` - server kit and guide for IDLC IT", "`.venv/` - virtual environments only work on the PC that made them"],
              ["`docs/` - status report and this guide; `DOCUMENTATION.md`, `ARCHITECTURE.md`", "`DEV_CREDENTIALS.md`, logs, caches, backups"],
          ], [WIDTH / 2, WIDTH / 2]),
          Spacer(1, 3),
          para("You start with an **empty database** and create your own admin account (step 5). If you need the "
               "owner's sample data, ask for it separately - it contains personal data."),
          Paragraph("2. Requirements", S["h1"]),
          table(["Item", "Requirement"], [
              ["Operating system", "Windows 10/11 or Windows Server (tested on Windows 11). Linux/macOS work with the usual path differences."],
              ["Python", "**3.12, 64-bit** (`py -3.12 --version`). The lock file is built for 3.12."],
              ["Internet", "Access to pypi.org / files.pythonhosted.org during installation."],
              ["Disk", "About 600 MB for the virtual environment."],
              ["Phone", "An authenticator app (Microsoft or Google Authenticator) for admin sign-in."],
              ["Optional", "MySQL 8 (section 6). Not needed for review."],
          ], [35 * mm, WIDTH - 35 * mm]),
          PageBreak()]

    # ------------------------------------------------------------------ 3
    s += [Paragraph("3. Install on your machine", S["h1"]),
          para("Open **PowerShell** and run the steps in order. Commands assume the folder `C:\\PoRR`."),
          Paragraph("Step 1 - Unzip", S["h2"]),
          code(r"""Expand-Archive PoRR_handover_2026-12-10.zip -DestinationPath C:\
cd C:\PoRR"""),
          Paragraph("Step 2 - Create the virtual environment", S["h2"]),
          code(r"""py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip"""),
          Paragraph("Step 3 - Install the exact, checksum-verified packages", S["h2"]),
          code(r""".\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock"""),
          para("If downloads time out, retry with `--timeout 120 --retries 5`, or use uv (faster, same checks):"),
          code(r"""uv pip install --python .venv\Scripts\python.exe --require-hashes -r requirements.lock"""),
          Paragraph("Step 4 - Create your .env (configuration)", S["h2"]),
          code(r"""Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
.\.venv\Scripts\python.exe manage.py generate_attachment_key"""),
          para("Open `.env` in a text editor and set at least:"),
          table(["Setting", "Value for review on your machine"], [
              ["DJANGO_DEBUG", "`True` (development mode)"],
              ["DJANGO_SECRET_KEY", "The 67-character value printed by the first command"],
              ["PORR_ATTACHMENT_ENCRYPTION_KEY", "The key printed by `generate_attachment_key`. Keep a copy: PDFs uploaded with it cannot be read without it"],
              ["DB_ENGINE", "`sqlite`"],
              ["PORR_MFA_REQUIRED_ROLES", "`ADMIN,SUPER_ADMIN` to test two-factor sign-in, or empty to skip it while reviewing"],
          ], [55 * mm, WIDTH - 55 * mm]),
          Paragraph("Step 5 - Create the database, master data and your admin account", S["h2"]),
          code(r""".\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_master_data
.\.venv\Scripts\python.exe manage.py createsuperuser"""),
          para("Expected: `Master data loaded. Companies: 4; departments configured: 59.` `createsuperuser` asks "
               "for a CIF number, email, first and last name and a password of **at least 12 characters**."),
          Paragraph("Step 6 - Start the application", S["h2"]),
          code(r""".\.venv\Scripts\python.exe manage.py runserver"""),
          para("Open **http://127.0.0.1:8000/** and sign in with your CIF and password. As Super Admin you are "
               "taken to **Set up two-factor sign-in**: scan the QR code with your authenticator app and enter the "
               "6-digit code. Every later sign-in asks for a code."),
          Paragraph("Step 7 - Verify", S["h2"]),
          code(r""".\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test"""),
          table(["Check", "Expected result"], [
              ["`manage.py check`", "System check identified no issues (0 silenced)"],
              ["`manage.py test`", "Ran 141 tests ... OK  (about 1.5 minutes)"],
              ["Login page", "IDLC logo and styling load (all assets are local - no internet needed)"],
              ["Admin sign-in", "Redirect to two-factor setup (if enabled), then the dashboard"],
              ["Sidebar", "Approval Queue, User Management, Audit Log, BORG/SORG Management ..."],
              ["Create a user, upload a PDF", "Department list loads after choosing a company; the PDF uploads"],
          ], [45 * mm, WIDTH - 45 * mm]),
          PageBreak()]

    # ------------------------------------------------------------------ 4
    s += [Paragraph("4. What changed for users (compared with the original version)", S["h1"]),
          table(["Area", "New behaviour"], [
              ["Sign-in", "5 wrong passwords lock that CIF for 15 minutes (`manage.py axes_reset_username <CIF>` unlocks)."],
              ["Two-factor", "PoRR Desk and Super Admin need an authenticator code after the password."],
              ["New accounts", "Must change the admin-set password at first sign-in; minimum 12 characters."],
              ["Sessions", "Signed out after 30 minutes idle and when the browser closes."],
              ["Approvals", "Only Pending documents can be approved/rejected; editing an approved document sends it back for re-approval."],
              ["Visibility", "BORG/SORG see approved documents only. UORM Common documents must include their own department."],
              ["Uploads", "Max 2 PDFs / 26 MB; PDFs with JavaScript, launch actions or embedded files are rejected; PDFs are encrypted on disk; attachments can be removed on Edit."],
              ["Exports", "Row limits (Excel 20,000 / PDF 3,000 / PNG 200) and 10 exports per user per minute."],
              ["Lists", "100 rows per page with page navigation; exports still contain every row."],
              ["Reading PDFs", "Click a file name to read the PDF in a new browser tab (download/print from the reader); a separate Download link saves a copy."],
              ["Audit Log", "New page for PoRR Desk / Super Admin: who did what and when; records cannot be changed."],
              ["Notifications", "30-day, 7-day and expired reminders; email when SMTP is configured."],
          ], [28 * mm, WIDTH - 28 * mm]),
          Paragraph("5. Production-style run on your machine (optional)", S["h1"]),
          para("`runserver` is for development only. To try the production server and settings locally, set in "
               "`.env`: `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost` (keep the strong secret "
               "and encryption keys - the app refuses to start without them when DEBUG is off), then:"),
          code(r""".\.venv\Scripts\python.exe manage.py collectstatic --noinput
.\.venv\Scripts\python.exe deploy\serve.py --port 8101"""),
          para("Open http://127.0.0.1:8101/. With DEBUG off, static files are not served by Python; for a full "
               "server setup (IIS in front, several workers, HTTPS, scheduled notification job) IDLC IT follows "
               "**deploy/README.md**."),
          Paragraph("6. Using MySQL (optional - not yet verified on a real server)", S["h1"]),
          para("1) Review and run `deploy/mysql/01_create_database.sql` as a MySQL admin (creates `porr_db`, a "
               "migration account and a least-privilege runtime account). 2) In `.env` set:"),
          code("""DB_ENGINE=mysql
DB_NAME=porr_db
# use porr_migrate for migrate, then switch to porr_app
DB_USER=porr_migrate
DB_PASSWORD=<password>
DB_HOST=127.0.0.1
DB_PORT=3306"""),
          para("3) Run `migrate`, `seed_master_data`, `createsuperuser`, then `manage.py test`. The audit migration "
               "creates database triggers: the account needs the **TRIGGER** privilege, and servers with binary "
               "logging may need `log_bin_trust_function_creators=1` (ask the DBA). Please report the test result "
               "- this is the first real MySQL run."),
          Paragraph("7. PostgreSQL", S["h1"]),
          callout("Not supported in this version",
                  "Setting `DB_ENGINE=postgres` does NOT connect to PostgreSQL - the app silently uses SQLite. "
                  "Adding support is a small, defined change: PostgreSQL option in settings, the `psycopg` driver "
                  "in requirements/lock, PostgreSQL versions of the audit triggers, a setup script, CI against "
                  "PostgreSQL, and a full test run on a real PostgreSQL server. Tell the owner if PostgreSQL is "
                  "the production database so this can be done before go-live.", BAD)]

    # ------------------------------------------------------------------ 8-10
    s += [Paragraph("8. Everyday commands", S["h1"]),
          para("Run from the `C:\\PoRR` folder; prefix each with `.\\.venv\\Scripts\\python.exe`."),
          table(["Command", "Purpose"], [
              ["manage.py runserver", "Start the development server (http://127.0.0.1:8000/)"],
              ["manage.py test", "Run all 141 automated tests"],
              ["manage.py createsuperuser", "Create a Super Admin"],
              ["manage.py changepassword <CIF>", "Set a user's password"],
              ["manage.py axes_reset_username <CIF>", "Unlock a CIF after 5 failed sign-ins"],
              ["manage.py reset_mfa <CIF>", "Reset two-factor sign-in (lost phone)"],
              ["manage.py send_expiry_notifications --dry-run", "Preview expiry notifications (drop --dry-run to send)"],
              ["manage.py encrypt_existing_attachments --dry-run", "Preview encrypting older unencrypted PDFs"],
              ["manage.py rotate_attachment_keys", "Re-encrypt PDFs with a new key (see DOCUMENTATION.md)"],
              ["deploy\\serve.py --port 8101", "Production-style server (waitress)"],
          ], [70 * mm, WIDTH - 70 * mm]),
          Paragraph("9. Troubleshooting", S["h1"]),
          table(["Symptom", "Fix"], [
              ["`Activate.ps1 cannot be loaded`", "Not needed - this guide calls `.venv\\Scripts\\python.exe` directly. Or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`."],
              ["pip: `Read timed out`", "Network/proxy issue. Retry with `--timeout 120 --retries 5`, use uv, or configure the company proxy for pip."],
              ["`DJANGO_SECRET_KEY is not set` / `too weak`", "Set a 50+ character key in `.env` (step 4)."],
              ["`PORR_ATTACHMENT_ENCRYPTION_KEY must be set`", "With DEBUG off the key is mandatory - run `generate_attachment_key` and put it in `.env`."],
              ["Asked for a 6-digit code without an app", "`manage.py reset_mfa <CIF>` and set up again, or set `PORR_MFA_REQUIRED_ROLES=` (empty) for local review."],
              ["`Too many failed sign-in attempts`", "Wait 15 minutes or `manage.py axes_reset_username <CIF>`."],
              ["Redirected to Change Password", "Accounts created by an admin must set their own password first (intended)."],
              ["`Download returns 403 - decryption key`", "The PDF was encrypted with a key that is not in `.env`; restore the original key."],
              ["Port 8000 already in use", "`manage.py runserver 127.0.0.1:8010`"],
              ["Buttons do nothing after editing a template", "Inline JavaScript is blocked by the Content Security Policy - put scripts in `static/js/` (the CSP test lists offenders)."],
          ], [58 * mm, WIDTH - 58 * mm]),
          KeepTogether([Paragraph("10. Further reading (inside the package)", S["h1"]),
          table(["File", "What it covers"], [
              ["DOCUMENTATION.md", "Features, roles, configuration, commands, business rules"],
              ["ARCHITECTURE.md", "17 diagrams: components, data model, data flows, security layers"],
              ["deploy/README.md", "Full server deployment for IDLC IT (IIS, MySQL, workers, HTTPS)"],
              ["docs/status/PoRR_Status_Report.pdf", "Every finding and fix, before vs after, performance results"],
              ["SECURITY_PERFORMANCE_ASSESSMENT.md", "The detailed assessment and remediation record"],
              ["loadtest/README.md", "Repeatable performance tests (copy of the data only)"],
          ], [62 * mm, WIDTH - 62 * mm])])]
    return s


def build():
    doc = SimpleDocTemplate(str(OUTPUT), pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN + 2 * mm, bottomMargin=MARGIN + 4 * mm,
                            title="PoRR - Deployment Guide", author="PoRR remediation",
                            subject="Deployment guide for R's machine")
    doc.build(story(), canvasmaker=NumberedCanvas)
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    build()
