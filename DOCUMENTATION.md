# IDLC PoRR — Project Documentation

**Policy Risk Register (PoRR)** — a web application for IDLC group companies to register
policy documents, route them through approval, track their validity and expiry, and report
coverage by company, division and department.

| | |
|---|---|
| **Version** | v1.1.4 (UORM report UI update) |
| **Stack** | Python 3.12 · Django 5.2 · SQLite (dev) / MySQL (prod) |
| **Status** | Functional prototype — running locally; not yet production-hardened |
| **Deployment guide (PDF)** | [docs/deployment/PoRR_Deployment_Guide.pdf](docs/deployment/PoRR_Deployment_Guide.pdf) — installing on a new machine |
| **Status report** | [docs/status/PoRR_Status_Report.pdf](docs/status/PoRR_Status_Report.pdf) — before/after of every fix (rebuilt after each change) |
| **Related** | [ARCHITECTURE.md](ARCHITECTURE.md) — diagrams and data flow · [MEMORY.md](MEMORY.md) — current status and next steps · `DEV_CREDENTIALS.md` — local accounts (not committed) |

---

## Table of contents

1. [Overview](#1-overview)
2. [Glossary](#2-glossary)
3. [Quick start (Windows)](#3-quick-start-windows)
4. [Project structure](#4-project-structure)
5. [Users and roles](#5-users-and-roles)
6. [Feature guide](#6-feature-guide)
   - 6.1 [Login and password](#61-login-and-password)
   - 6.2 [Dashboards](#62-dashboards)
   - 6.3 [Document Register](#63-document-register)
   - 6.4 [Submitting a document](#64-submitting-a-document)
   - 6.5 [Approval queue — approve or reject](#65-approval-queue--approve-or-reject)
   - 6.6 [Rejected documents and resubmission](#66-rejected-documents-and-resubmission)
   - 6.7 [Discontinuing a document](#67-discontinuing-a-document)
   - 6.8 [PDF attachments](#68-pdf-attachments)
   - 6.9 [Report Download](#69-report-download)
   - 6.10 [Unique Document List](#610-unique-document-list)
   - 6.11 [Expiry notifications](#611-expiry-notifications)
   - 6.12 [User Registration and User Management](#612-user-registration-and-user-management)
   - 6.13 [BORG/SORG (division) management](#613-borgsorg-division-management)
   - 6.14 [Role & Permission Management](#614-role--permission-management)
   - 6.15 [Audit Log](#615-audit-log)
7. [Business rules reference](#7-business-rules-reference)
8. [Data dictionary](#8-data-dictionary)
9. [URL reference](#9-url-reference)
10. [Management commands](#10-management-commands)
11. [Configuration (.env)](#11-configuration-env)
12. [Master data](#12-master-data)
13. [Testing](#13-testing)
14. [Operations](#14-operations)
15. [Production deployment checklist](#15-production-deployment-checklist)
16. [Known issues](#16-known-issues)
17. [Troubleshooting](#17-troubleshooting)
18. [Version history](#18-version-history)

---

## 1. Overview

PoRR replaces spreadsheet tracking of policy documents across the IDLC group. It answers three
questions for risk management:

1. **Does each department have the policies it should?** — every document is assigned to one
   department (*One-off*) or several (*Common*).
2. **Are those policies still valid?** — each approved document is classified as *Valid*,
   *Expired*, *Not set* or *N/A* from its validity date.
3. **Who signed off?** — documents submitted by department users go to the PoRR Desk for
   approval; reviewers, dates and rejection reasons are recorded.

### Scope by phase

| Phase | Delivered |
|---|---|
| Phase 1 — Foundation | CIF-number login, 4 companies, 59 departments, roles, user creation, role-aware dashboard |
| Phase 2 — Document management | Document submission, One-off/Common assignment, PDF upload (max 2, 25 MB), approval/rejection, resubmission, protected download |
| v1.0.x — Divisions | BORG/SORG (Division Head) role, divisions and department mapping, division-scoped dashboard and reports, audit events |
| v1.1.3 | Aging column, N/A validity, optional attachment encryption, in-app expiry notifications, report filters, change password |
| v1.1.4 | Report page UI refresh |

**Not yet built:** email notifications and password reset, MFA/SSO, document deletion,
attachment removal, document versioning history, production deployment.

---

## 2. Glossary

| Term | Meaning |
|---|---|
| **PoRR** | Policy Risk Register — this application |
| **CIF number** | Employee identifier used as the login ID |
| **UORM** | Unit Operational Risk Manager — department-level user who submits documents |
| **Team ERM** | Enterprise Risk Management team — read-only group-wide view (role code `HOD`) |
| **BORG/SORG** | Business / Support Operational Risk Group head — sees the departments mapped to one division (role code `DIVISION_HEAD`) |
| **PoRR Desk** | Application administrators who approve documents and manage users (role code `ADMIN`) |
| **Division** | A group of departments inside one company, headed by a BORG/SORG user |
| **One-off document** | Applies to exactly one department (shown in the UI as "On-Off Document") |
| **Common document** | Applies to two or more departments of the same company |
| **Validity status** | `VALID`, `EXPIRED`, `NOT_SET` or `NA` — see [§7](#7-business-rules-reference) |
| **Discontinued** | A document withdrawn from use; hidden from registers, dashboards and reports |
| **PPG** | Policy, Procedure and Guideline |
| **DOA/DLA** | Delegation of Authority / Delegation of Lending Authority |

---

## 3. Quick start (Windows)

### Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11 or 3.12 | 3.12 is used on this machine |
| `uv` *(optional)* | any | Fast installer; plain `pip` works too |
| MySQL Server | 8.x | Only for production (`DB_ENGINE=mysql`) |

### Set up

Open PowerShell in the project folder (`IDLC_PoRR_V.1.-Master`):

```powershell
# 1. Create the virtual environment
py -3.12 -m venv .venv                 # or: uv venv --python 3.12 .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt        # or: uv pip install -r requirements.txt

# 3. Configuration
Copy-Item .env.example .env            # skip if .env already exists; then edit values

# 4. Database
python manage.py migrate
python manage.py seed_master_data      # companies + departments (safe to re-run)
python manage.py createsuperuser       # asks for CIF, email, first and last name

# 5. Run
python manage.py runserver
```

Open **http://127.0.0.1:8000/** and sign in with the CIF number and password.

> The project as delivered already contains a populated `db.sqlite3` (6 users, 10 documents).
> When using that database, skip `seed_master_data` and `createsuperuser`. Local accounts are
> listed in `DEV_CREDENTIALS.md`.

### Everyday commands

| Task | Command |
|---|---|
| Start the server | `.\.venv\Scripts\python.exe manage.py runserver` |
| Run all tests | `python manage.py test` |
| Reset a password | `python manage.py changepassword <CIF>` |
| Open the Django shell | `python manage.py shell` |
| Check configuration | `python manage.py check` |

---

## 4. Project structure

```text
IDLC_PoRR_V.1.-Master/
├── manage.py                     Django command-line entry point
├── requirements.txt              Python dependencies
├── .env / .env.example           Configuration and secrets (.env is git-ignored)
├── db.sqlite3                    Development database
├── porr_project/                 Project package
│   ├── settings.py               Settings (reads .env)
│   ├── urls.py                   All 31 URL routes (apps have no urls.py)
│   └── wsgi.py / asgi.py         Server entry points
├── organization/                 Companies, divisions, departments, audit events
│   ├── models.py  views.py  forms.py  admin.py
│   └── management/commands/      seed_master_data, move_sfd_department_to_idlc_il
├── accounts/                     Custom User (CIF login), roles, permission switches
│   └── models.py  views.py  forms.py  admin.py
├── documents/                    Document register, workflow, attachments
│   ├── models.py  views.py  forms.py
│   └── management/commands/      generate_attachment_key, encrypt_existing_attachments
├── dashboard/                    Dashboards, reports, expiry notifications
│   ├── views.py                  Role dashboards
│   ├── reporting.py              Report Download + Unique Document List + exports
│   ├── context_processors.py     Notification banner + approval badge
│   └── management/commands/      send_expiry_notifications
├── audit/                        Append-only audit log (model, signals, Audit Log page)
├── deploy/                       Production kit: waitress launcher, IIS, MySQL, Task Scheduler, guide
├── loadtest/                     Load-test and performance tools (run on a COPY only)
├── .github/workflows/ci.yml      Automated checks on every push
├── static/js/                    Page scripts (no inline JavaScript - Content Security Policy)
├── static/vendor/                Bootstrap and Inter font, self-hosted
├── templates/                    HTML templates (base.html holds the sidebar)
│   ├── accounts/  dashboard/  documents/  organization/
├── static/images/idlc-logo.png   Logo
├── storage/porr/<doc_id>/        Uploaded PDFs (outside the web root)
└── *_BN.txt                      Release notes (Bengali) for each update
```

| App | Depends on | Owns |
|---|---|---|
| `organization` | — | Company, Division, Department, OrganizationAuditEvent |
| `accounts` | organization | User, RolePermissionSettings |
| `documents` | organization, accounts | Document, DocumentDepartment, DocumentAttachment |
| `dashboard` | all of the above | ExpiryNotification, reporting |

---

## 5. Users and roles

Every user has exactly one role. The role decides the sidebar menu, the dashboard and the data
the user can see.

| Role (code) | UI label | Organisation assignment | In one sentence |
|---|---|---|---|
| `UORM` | User - UORM | Company **and** department (required) | Submits documents for their department and sees that department's register and reports |
| `HOD` | Team ERM | Company and department (required) | Read-only, group-wide view of approved documents with register exports |
| `DIVISION_HEAD` | BORG/SORG | One active division (company is taken from it) | Read-only view of the departments mapped to their division |
| `ADMIN` | PoRR Desk | Optional | Approves documents, manages users, divisions and permission switches |
| `SUPER_ADMIN` | Super Admin | None | Everything PoRR Desk can do, plus creating admin accounts and Django admin |

### What each role can do

| Capability | UORM | Team ERM | BORG/SORG | PoRR Desk | Super Admin |
|---|:-:|:-:|:-:|:-:|:-:|
| View dashboard | ✔ own dept | ✔ all companies | ✔ own division | ✔ | ✔ |
| View Document Register | ✔ own dept | ✔ ¹ | ✔ ² | ✔ | ✔ |
| Export register (Excel / PDF) | — | ✔ ¹ | — | — | — |
| Add document | ✔ (needs approval) | — | — | ✔ (auto-approved) | ✔ (auto-approved) |
| Edit document | own pending / rejected | — | — | any | any |
| Approve / reject | — | — | — | ✔ | ✔ |
| Discontinue / reinstate | — | — | — | ✔ | ✔ |
| Download attached PDF | ✔ own dept | — | — | ✔ | ✔ |
| Report Download | ✔ own dept | — | ✔ ³ | ✔ | ✔ |
| Unique Document List | — | ✔ ³ | ✔ ³ | ✔ | ✔ |
| Receive expiry notifications | ✔ | — | ✔ | — | — |
| Register users | — | — | — | ✔ (not admins) | ✔ |
| Enable / disable users | — | — | — | ✔ (not admins) | ✔ |
| Manage divisions | — | — | — | ✔ | ✔ |
| Role & Permission Management | — | — | — | ✔ | ✔ |
| Django admin `/admin/` | — | — | — | — | ✔ |

¹ Only while *Team ERM global read* is on. ² Division-scoped unless *BORG/SORG global read* is on.
³ Only while the matching *report download* switch is on. See [§6.14](#614-role--permission-management).

---

## 6. Feature guide

### 6.1 Login and password

| Item | Detail |
|---|---|
| URL | `/` |
| Credentials | CIF number + password |
| After login | Redirect to `/dashboard/` |
| Inactive account | Cannot sign in |
| Change password | Sidebar → **Change Password** (`/account/change-password/`); Django password validators apply |
| Forgotten password | No self-service yet — an administrator runs `manage.py changepassword <CIF>` |
| Failed attempts | **5 wrong passwords** for the same CIF from the same computer lock sign-in for **15 minutes** (page: *Too many failed sign-in attempts*, HTTP 429). A successful sign-in resets the counter. Unlock early: `manage.py axes_reset_username <CIF>` |
| Session timeout | Signed out after **30 minutes without activity** (`SESSION_IDLE_TIMEOUT_MINUTES`) and when the browser is closed |
| New accounts | Must **change the administrator-set password at first sign-in** before using the system. Minimum password length is 12 characters |
| Two-factor sign-in | **PoRR Desk and Super Admin** must enter a 6-digit code from an authenticator app (Microsoft/Google Authenticator) after the password. First sign-in shows a QR code to set it up. Lost phone: Super Admin runs `manage.py reset_mfa <CIF>`. Roles: `PORR_MFA_REQUIRED_ROLES` |
| Logout | Sidebar → **Logout** (POST) |

### 6.2 Dashboards

`/dashboard/` shows a different dashboard for each role.

| Role | What the dashboard shows | Counting basis |
|---|---|---|
| UORM | Status cards (Total, Valid, Expired, Not set, N/A, Valid %, Expired %) and a summary by document type for the user's department | Unique **approved** documents in the department |
| Team ERM | One summary per active company | Every non-discontinued document, per department assignment, any workflow status |
| BORG/SORG | Division totals, a per-department table (including empty units) and a document-by-department list | Documents in the division's mapped departments, any workflow status |
| PoRR Desk / Super Admin | One card per company; choose a company (`?company=<id>`) for department and category breakdowns | Every non-discontinued document, per department assignment |

A BORG/SORG user with no division yet sees a *"Division assignment pending"* page.
UORM and BORG/SORG users also see the **expiry notification banner** at the top of the dashboard.

> Counting bases differ between dashboards and reports. See [Known issues](#16-known-issues).

### 6.3 Document Register

`/documents/` lists documents, **one row per document per department** (a Common document
assigned to three departments appears three times).

| Role | Rows shown | Filters | Actions |
|---|---|---|---|
| UORM | Approved documents of their department, plus their own submissions in any status | — | Edit own pending/rejected, download PDF |
| Team ERM | All approved documents | Company, department, status (multi-select) | **Export Excel / PDF** |
| BORG/SORG | **Approved** documents of the division's departments | Company, department (only with global read) | View |
| PoRR Desk / Super Admin | All approved documents | Company, department | Edit, discontinue, download |

Columns include company, department, document type, name, version, policy owner, final
approval authority, approval date, validity date and validity status.

The table shows **100 rows per page** (First / Previous / Next / Last); filters are kept when
changing page and row numbers continue across pages. Excel/PDF exports always contain every row.

### 6.4 Submitting a document

Sidebar → **Add New Document** (`/documents/new/`). Available to UORM, PoRR Desk and Super Admin.

| Field | Required | Rules |
|---|:-:|---|
| Company | ✔ | UORM: fixed to their own company |
| Document type | ✔ | Core Policy · Core PPG · Other Policy · Critical Memo · SLA · DOA/DLA · Regulatory Agreement/MOU |
| Name | ✔ | Up to 150 characters |
| Criteria | ✔ | **One-off** = exactly one department; **Common** = two or more |
| Departments | ✔ | Must belong to the chosen company. UORM + One-off = their own department automatically. UORM + Common = **must include their own department** |
| Version number | | Free text |
| Policy owner | ✔ | Up to 50 characters |
| Final approval authority | ✔ | Up to 50 characters |
| Approval date | | Required when validity mode is *Two years* |
| Validity mode | ✔ | **Manual** (enter a date) · **Two years** (approval date + 2 years) · **N/A** (never expires) |
| Validity date | Manual only | Cannot be earlier than the approval date |
| Attachments | ✔ on create | PDF only, max **2 files**, max **25 MB combined** |

**Result:** a UORM submission is saved as **Pending Approval** and appears in the PoRR Desk
approval queue. A document created by PoRR Desk or Super Admin is saved as **Approved**
immediately.

### 6.5 Approval queue — approve or reject

PoRR Desk / Super Admin → **Approval Queue** (`/approvals/`). The sidebar badge shows the
number of pending documents.

1. Open a document with **Review** (`/documents/<id>/review/`).
2. Check the details and read the attachments — click a file name to open it in a new tab.
3. **Approve**, or **Reject** with a reason (a reason is mandatory).

Approval and rejection record the reviewer and time on the document.

**Safeguards:** only documents that are **Pending** can be approved or rejected (the buttons are
hidden otherwise); discontinued documents cannot be approved, rejected or edited; and if the
document is changed after you opened the review page, the decision is refused and you are asked
to review the latest version.

**Editing an approved document** (PoRR Desk / Super Admin) sends it back to the Approval Queue —
it must be re-approved before it reappears in the approved register.

### 6.6 Rejected documents and resubmission

* PoRR Desk sees all rejected documents under **Rejected Documents** (`/documents/rejected/`).
* The submitting UORM sees the rejection reason in their register, edits the document
  (`/documents/<id>/edit/`) and saves. The document returns to **Pending** and the previous
  reason is cleared.
* On edit, existing attachments are kept; new files are added within the 2-file / 25 MB limit.

### 6.7 Discontinuing a document

PoRR Desk / Super Admin can **Discontinue** a document from the register. It is then hidden
from registers, dashboards, reports and expiry notifications, and listed under
**Discontinued List** (`/documents/discontinued/`), where it can be **reinstated**. The time
and the user who discontinued it are recorded.

### 6.8 PDF attachments

| Aspect | Behaviour |
|---|---|
| Accepted files | `.pdf` whose content starts with `%PDF-` |
| Limits | 2 files per document, 25 MB per file and combined |
| Storage | `storage/porr/<document_id>/<random-uuid>.pdf` (original name kept in the database) |
| Reading | Click the **file name** (Review and Edit pages): the PDF opens in a **new browser tab** in the browser's PDF reader, which has its own Download and Print buttons. URL `/attachments/<id>/view/` |
| Download | The small **Download** link next to the file name saves a copy (`/attachments/<id>/download/`). Both are permission-checked on every request, never cached by the browser, and recorded in the Audit Log |
| Who can download | PoRR Desk, Super Admin; UORM for their department's approved documents or their own submissions |
| Encryption at rest | **On** when `PORR_ATTACHMENT_ENCRYPTION_KEY` is set (required in production): every new upload is encrypted before it is written (`.enc` file); downloads decrypt automatically. Older plaintext files: `manage.py encrypt_existing_attachments` |
| Upload checks | Max **2 files / 26 MB per request** (refused before upload is read); PDFs containing JavaScript, launch actions, embedded files, rich media, XFA forms, submit/import actions, or password protection are **rejected** with an explanation |
| Removing / replacing | On **Edit**, tick **Remove** next to an existing PDF (e.g. to replace it with a new upload). A document always keeps at least one PDF; removals are recorded in the Audit Log |

### 6.9 Report Download

Sidebar → **Report Download** (`/reports/`). Not available to Team ERM.

**Filters**

| Filter | Parameter | Notes |
|---|---|---|
| Report type | `report_type[]` | **Overall** (admins only), **Category**, **Unit** (needs departments), **Details** (needs a status) |
| Company | `company[]` | Admins choose freely; UORM and BORG/SORG are fixed to their scope |
| Department | `department[]` | Limited to the user's allowed departments |
| Document type | `document_type[]` | Multi-select |
| Document status | `status[]` | Valid · Expired · N/A |
| Approval date range | `from_date`, `to_date` | Filters on approval date |
| Output | `format` | Leave empty for the web page, or `xlsx`, `pdf`, `png` |

**Report sections**

| Section | Content |
|---|---|
| Overall company-wise summary | Totals and Valid/Expired percentages per company with a grand total |
| Category summary | Counts per document type per company |
| Unit summary | Counts per department with Valid % and Expired % |
| Document details | SL, company, department, name, type, version, approval date, validity date, status, **aging** ("N days remaining", "Expires today", "N days overdue") |

Reports count **approved, non-discontinued** documents only, one row per department assignment.
PDF output is A4 landscape with an "Internal Use Only – IDLC" footer and page numbers.

### 6.10 Unique Document List

Sidebar → **Unique Document List** (`/documents/unique/`). One row per approved document, with
all its departments joined into one column. Filter by company and document type; export to
Excel, PDF or PNG. Not available to UORM.

### 6.11 Expiry notifications

A daily job (`send_expiry_notifications`, scheduled at 08:00) notifies the **UORM users of the
document's departments** and the **BORG/SORG heads** of the divisions those departments belong to.

| Stage | When | Sent |
|---|---|---|
| 30-day | Validity date is 8–30 days away | once |
| 7-day | 0–7 days away (including the expiry day) | once |
| Expired | Expired within the last 30 days (`PORR_EXPIRED_LOOKBACK_DAYS`) | once |

* Date **windows** (not one exact day) mean a missed daily run is caught up the next day.
* In-app notifications appear on the dashboard; **Close** dismisses one.
* When SMTP is configured (`EMAIL_HOST` …), each recipient also gets **one summary email** per run.
* Preview without changing anything: `manage.py send_expiry_notifications --dry-run`.
* Approved, active documents only; N/A-validity and discontinued documents are skipped.

### 6.12 User Registration and User Management

**User Registration** (`/users/new/`), PoRR Desk / Super Admin:

| Field | Rules |
|---|---|
| First name, last name | Required |
| CIF number | Unique, max 20 characters |
| Email | Unique |
| Role | PoRR Desk cannot create PoRR Desk or Super Admin accounts |
| Company / department | Required for UORM and Team ERM; department list loads after choosing a company. BORG/SORG: company only |
| Password + confirmation | At least 12 characters and passes Django's password validators |

**User Management** (`/users/`) lists users by role and company, with:

* **Enable / Disable** — PoRR Desk cannot disable admin accounts; nobody can disable themselves.
* **Assign / Change Division** for BORG/SORG users — the second step of BORG/SORG onboarding.

Super Admin accounts are not listed here; manage them in Django admin.

### 6.13 BORG/SORG (division) management

Sidebar → **BORG/SORG Management** (`/organization/divisions/`), PoRR Desk / Super Admin.

* Create or edit a division: company, name, optional code, active flag.
* Map departments with a searchable checklist. A department can belong to only one division,
  so departments already mapped elsewhere cannot be selected.
* **Deactivating a division also disables its BORG/SORG users.** Reactivating the division does
  not re-enable them; do that in User Management.
* Every create, mapping change, status change and head assignment is written to the
  organisation audit log (viewable read-only in Django admin).

### 6.14 Role & Permission Management

Sidebar → **Role & Permission Management** (`/users/role-permissions/`). Four system-wide
switches:

| Switch | Default | Effect |
|---|:-:|---|
| Team ERM — global read | On | Team ERM can open the Document Register (all approved documents) and its exports |
| Team ERM — report download | On | Team ERM can open the Unique Document List |
| BORG/SORG — global read | Off | When on, BORG/SORG see all documents instead of only their division |
| BORG/SORG — report download | On | BORG/SORG can use Report Download and the Unique Document List |

Team ERM and BORG/SORG can never edit, approve, reject or discontinue documents.

---

### 6.15 Audit Log

Sidebar → **Audit Log** (`/audit/`), PoRR Desk / Super Admin. A permanent record of who did what
and when — entries can never be edited or deleted (enforced by the application **and** by
database triggers).

| Recorded actions | Details kept |
|---|---|
| Sign-in, failed sign-in (CIF only, never the password), sign-out, password change | user, IP address, browser, time |
| User created, activated, deactivated; BORG/SORG division assigned | before → after values |
| Role & permission switches changed | only the switches that changed, before → after |
| Division created / edited / (de)activated | including which BORG/SORG accounts were disabled |
| Document created, edited (field-by-field before → after), approved, rejected (with reason), discontinued, reinstated | document number and name |
| PDF uploaded, viewed, downloaded, removed | file name and document number |

Filters: action, user CIF, object ID (e.g. document number), date range. 100 rows per page.

## 7. Business rules reference

### Validity status

| Condition (checked in this order) | Status |
|---|---|
| Workflow status is not Approved | `PENDING` / `REJECTED` |
| Validity mode is N/A | `NA` |
| No validity date | `NOT_SET` |
| Validity date is before today | `EXPIRED` |
| Otherwise (including the expiry day itself) | `VALID` |

**Valid % / Expired %** = Valid (or Expired) ÷ (Valid + Expired), shown to one decimal place.

### Workflow

| From | Action | Who | To |
|---|---|---|---|
| — | Submit | UORM | Pending |
| — | Create | PoRR Desk / Super Admin | Approved |
| Pending | Approve | PoRR Desk / Super Admin | Approved |
| Pending | Reject (reason required) | PoRR Desk / Super Admin | Rejected |
| Pending / Rejected | Edit and save | Submitting UORM | Pending |
| Approved | Edit and save | PoRR Desk / Super Admin | Pending (must be re-approved) |
| Any | Discontinue / reinstate | PoRR Desk / Super Admin | flag only — status unchanged |

### Organisation

* A user's department must belong to the user's company.
* UORM and Team ERM users must have a company and department.
* Only BORG/SORG users can hold a division, and it must be active.
* A department belongs to at most one division, in the same company.
* Companies, departments, divisions and users that are referenced cannot be deleted
  (database `PROTECT`).

---

## 8. Data dictionary

### `organization_company`

| Field | Type | Notes |
|---|---|---|
| `code` | varchar(20), unique | FPLC, SL, IL, AML |
| `name` | varchar(150) | |
| `is_active` | bool | |

### `organization_division`

| Field | Type | Notes |
|---|---|---|
| `company_id` | FK → company | |
| `name` | varchar(150) | Unique within the company |
| `code` | varchar(40) | Optional |
| `is_active` | bool | |
| `created_at`, `updated_at` | datetime | |

### `organization_department`

| Field | Type | Notes |
|---|---|---|
| `company_id` | FK → company | |
| `division_id` | FK → division, nullable | BORG/SORG mapping |
| `code` | varchar(40) | Unique within the company |
| `name` | varchar(200) | |
| `is_active` | bool | |

### `organization_organizationauditevent`

| Field | Type | Notes |
|---|---|---|
| `actor_id` | FK → user | |
| `action` | varchar(40) | e.g. `DIVISION_CREATE` |
| `object_type`, `object_id` | varchar / bigint | What was changed |
| `description` | text | Human-readable detail |
| `created_at` | datetime | |

### `accounts_user`

| Field | Type | Notes |
|---|---|---|
| `cif_number` | varchar(20), unique | **Login ID** |
| `email` | unique | |
| `first_name`, `last_name` | varchar | |
| `role` | varchar(20) | `UORM`, `HOD`, `DIVISION_HEAD`, `ADMIN`, `SUPER_ADMIN` |
| `company_id`, `department_id`, `division_id` | FK, nullable | See organisation rules |
| `is_active`, `is_staff`, `is_superuser` | bool | Standard Django flags |
| `password`, `last_login`, `date_joined` | | Standard Django fields |

### `accounts_rolepermissionsettings` (single row, id = 1)

| Field | Type | Default |
|---|---|---|
| `team_erm_global_read` | bool | True |
| `team_erm_report_download` | bool | True |
| `borg_sorg_global_read` | bool | False |
| `borg_sorg_report_download` | bool | True |
| `updated_by_id`, `updated_at` | FK / datetime | Last change |

### `documents_document`

| Field | Type | Notes |
|---|---|---|
| `company_id` | FK → company | |
| `document_type` | varchar(30) | 7 types — see [§6.4](#64-submitting-a-document) |
| `name` | varchar(150) | |
| `criteria` | varchar(10) | `ONE_OFF`, `COMMON` |
| `version_number` | varchar(50) | Optional |
| `policy_owner`, `final_approval_authority` | varchar(50) | |
| `approval_date`, `validity_date` | date, nullable | |
| `validity_mode` | varchar(12) | `MANUAL`, `TWO_YEARS`, `NA` |
| `workflow_status` | varchar(10) | `PENDING`, `APPROVED`, `REJECTED` |
| `submitted_by_id`, `submitted_at` | FK / datetime | |
| `reviewed_by_id`, `reviewed_at`, `rejection_reason` | FK / datetime / text | Set on approve or reject |
| `is_discontinued`, `discontinued_at`, `discontinued_by_id` | | Discontinue flag |
| `is_deleted`, `deleted_at` | | Soft delete — reserved, not used by any screen |
| `created_at`, `updated_at` | datetime | |

Indexes: (company, workflow_status), (workflow_status, is_deleted), (validity_date).

### `documents_documentdepartment`

| Field | Type | Notes |
|---|---|---|
| `document_id` | FK → document | Cascade delete |
| `department_id` | FK → department | Unique together with document |

### `documents_documentattachment`

| Field | Type | Notes |
|---|---|---|
| `document_id` | FK → document | |
| `file` | path | `porr/<doc_id>/<uuid>.pdf` (or `.enc` once encrypted) |
| `is_encrypted` | bool | |
| `original_name` | varchar(255) | File name shown on download |
| `size_bytes` | bigint | |
| `uploaded_at` | datetime | |

### `dashboard_expirynotification`

| Field | Type | Notes |
|---|---|---|
| `recipient_id` | FK → user | |
| `document_id` | FK → document | |
| `expiry_date` | date | Unique with recipient and document |
| `message` | varchar(500) | |
| `is_dismissed`, `dismissed_at` | | Set when the user closes it |
| `created_at` | datetime | |

---

## 9. URL reference

| Path | Name | Method | Access | Purpose |
|---|---|---|---|---|
| `/` | `login` | GET, POST | Public | Login |
| `/logout/` | `logout` | POST | Logged in | Logout |
| `/account/change-password/` | `change_password` | GET, POST | Logged in | Change own password |
| `/dashboard/` | `dashboard` | GET | Logged in | Role dashboard |
| `/notifications/<pk>/dismiss/` | `dismiss_expiry_notification` | POST | Recipient | Close a notification |
| `/reports/` | `report_download` | GET | All except Team ERM | Report page and exports |
| `/documents/unique/` | `unique_document_list` | GET | All except UORM | Unique document list and exports |
| `/documents/` | `document_list` | GET | Logged in (scoped) | Document Register |
| `/documents/export/excel/` | `document_register_export_excel` | GET | Team ERM | Register Excel |
| `/documents/export/pdf/` | `document_register_export_pdf` | GET | Team ERM | Register PDF |
| `/documents/new/` | `document_create` | GET, POST | UORM, admins | New document |
| `/documents/<pk>/edit/` | `document_edit` | GET, POST | Submitter, admins | Edit / resubmit |
| `/documents/<pk>/review/` | `document_review` | GET | Admins | Review page |
| `/documents/<pk>/approve/` | `document_approve` | POST | Admins | Approve |
| `/documents/<pk>/reject/` | `document_reject` | POST | Admins | Reject with reason |
| `/documents/<pk>/toggle-discontinue/` | `toggle_discontinue` | POST | Admins | Discontinue / reinstate |
| `/documents/discontinued/` | `discontinue_list` | GET | Admins | Discontinued list |
| `/documents/rejected/` | `rejected_documents` | GET | Admins | Rejected list |
| `/approvals/` | `approval_queue` | GET | Admins | Pending approvals |
| `/attachments/<pk>/view/` | `attachment_view` | GET | Scoped | Read PDF in the browser (new tab) |
| `/attachments/<pk>/download/` | `attachment_download` | GET | Scoped | Download PDF |
| `/users/` | `user_list` | GET | Admins | User Management |
| `/users/new/` | `create_user` | GET, POST | Admins | User Registration |
| `/users/<pk>/toggle-status/` | `toggle_user_status` | POST | Admins | Enable / disable |
| `/users/<pk>/assign-division/` | `assign_division` | GET, POST | Admins | Assign BORG/SORG division |
| `/users/role-permissions/` | `role_permission_settings` | GET, POST | Admins | Permission switches |
| `/users/departments/?company=<id>` | `departments_for_company` | GET (JSON) | Admins, UORM (own company) | Department list for forms |
| `/organization/divisions/` | `division_list` | GET | Admins | Divisions |
| `/organization/divisions/new/` | `division_create` | GET, POST | Admins | New division |
| `/organization/divisions/<pk>/edit/` | `division_edit` | GET, POST | Admins | Edit division and mapping |
| `/organization/divisions/<pk>/toggle-status/` | `division_toggle_status` | POST | Admins | Activate / deactivate |
| `/admin/` | — | | Super Admin | Django admin |

"Admins" = PoRR Desk and Super Admin.

---

## 10. Management commands

Run from the project folder with the virtual environment active.

| Command | What it does | When |
|---|---|---|
| `python manage.py seed_master_data` | Creates or updates the 4 companies and 59 departments. Safe to re-run | Fresh install |
| `python manage.py move_sfd_department_to_idlc_il` | Moves *Structured Finance Department (SFD)-IDLCIL* from FPLC to IDLC IL. Refuses to merge if the wrong record already has documents or users | One-off data fix |
| `python manage.py send_expiry_notifications [--dry-run]` | 30-day, 7-day and expired notifications (in-app; email when SMTP is set) | **Daily** (Task Scheduler) |
| `python manage.py generate_attachment_key` | Prints a new Fernet key for `PORR_ATTACHMENT_ENCRYPTION_KEY` | Before enabling encryption |
| `python manage.py encrypt_existing_attachments [--dry-run]` | Encrypts plaintext PDFs; verifies each file, commits atomically, then removes the plaintext copy (and lists any it could not delete) | Once, after setting the key |
| `python manage.py rotate_attachment_keys` | Re-encrypts every PDF with the first key in `PORR_ATTACHMENT_ENCRYPTION_KEY` | Key rotation |
| `python deploy\serve.py --port 8101 --behind-proxy` | Production web worker (waitress) — see `deploy/README.md` | Production |
| `python manage.py createsuperuser` | Creates a Super Admin (asks for CIF, email, names) | Fresh install |
| `python manage.py axes_reset_username <CIF>` | Unlocks a CIF that was locked after 5 failed sign-in attempts (`axes_reset` clears all lockouts) | Locked-out user |
| `python manage.py reset_mfa <CIF>` | Removes a user's authenticator device (lost/replaced phone); they set it up again at next sign-in | Lost phone |
| `python manage.py changepassword <CIF>` | Sets a user's password | Password reset |

> **Encryption key warning:** if `PORR_ATTACHMENT_ENCRYPTION_KEY` is lost, encrypted PDFs
> cannot be recovered. Back up the database and `storage/` before encrypting, keep the key in a
> separate secure location, and never put it in a ZIP file or Git.

---

## 11. Configuration (.env)

| Variable | Required | Default | Description |
|---|:-:|---|---|
| `DJANGO_SECRET_KEY` | **Always** | none — the app refuses to start without it | Random string. With `DJANGO_DEBUG=False` it must be ≥ 50 characters and not the example placeholder. Generate: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_DEBUG` | | `False` | Set `True` only on a developer machine (only the value `true` enables it) |
| `DJANGO_ALLOWED_HOSTS` | Prod | `127.0.0.1,localhost` | Comma-separated host names |
| `DB_ENGINE` | | `sqlite` | `sqlite` or `mysql` |
| `DB_NAME` | MySQL | `porr_db` | |
| `DB_USER` | MySQL | `porr_app` | Least-privilege account |
| `DB_PASSWORD` | MySQL | empty | |
| `DB_HOST` / `DB_PORT` | MySQL | `127.0.0.1` / `3306` | |
| `PORR_ATTACHMENT_ENCRYPTION_KEY` | **Prod** | empty | Fernet key(s), newest first, comma-separated for rotation. Required when `DJANGO_DEBUG=False` |
| `AXES_FAILURE_LIMIT` / `AXES_COOLOFF_MINUTES` | | `5` / `15` | Sign-in lockout |
| `SESSION_IDLE_TIMEOUT_MINUTES` | | `30` | Idle sign-out |
| `DJANGO_HTTPS` | Prod | `False` | `True` enables HTTPS redirect, secure cookies and HSTS (after the certificate is installed) |
| `DJANGO_HSTS_SECONDS`, `DJANGO_HSTS_INCLUDE_SUBDOMAINS`, `DJANGO_BEHIND_PROXY`, `DJANGO_CSRF_TRUSTED_ORIGINS` | | | HTTPS details — see `deploy/README.md` |
| `PORR_EXPORT_MAX_ROWS_XLSX` / `_PDF` / `_PNG`, `PORR_EXPORTS_PER_MINUTE` | | `20000` / `3000` / `200`, `10` | Export limits |
| `PORR_LOG_DIR`, `PORR_CACHE_DIR` | | `logs/`, `.cache/` | Security log and shared cache folders |
| `PORR_MFA_REQUIRED_ROLES` | | `ADMIN,SUPER_ADMIN` | Roles that need an authenticator code; empty = off (e.g. developer machine) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | | empty | SMTP; when set, expiry notifications are also emailed |
| `PORR_SITE_URL` | | empty | Site address used in email links |
| `PORR_EXPIRED_LOOKBACK_DAYS` | | `30` | Expired reminders cover documents expired within this many days |
| `PORR_CSP_REPORT_ONLY` | | `False` | `True` reports Content-Security-Policy violations without blocking (for testing a policy change) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | — | empty | Reserved for a later phase (not used yet) |

Fixed in `settings.py`: time zone **Asia/Dhaka**, language **en-gb**, uploads in `storage/`,
`collectstatic` output in `staticfiles/`.

---

## 12. Master data

| Code | Company | Departments | Divisions (current dev DB) |
|---|---|:-:|---|
| FPLC | IDLC Finance PLC | 39 | Test Division |
| SL | IDLC SL | 6 | — |
| IL | IDLC IL | 7 (incl. SFD-IDLCIL) | — |
| AML | IDLC AML | 7 | Test Division-2 |
| | **Total** | **59** | |

Department names and codes are defined in
`organization/management/commands/seed_master_data.py`.

---

## 13. Testing

```powershell
python manage.py test               # all apps
python manage.py test documents     # one app
```

Current result: **141 tests — all pass** (2026-12-10). The four tests that were out of date on delivery have been updated to the current design.

| Area | Covered by tests |
|---|---|
| User model rules, registration form | ✔ |
| Division mapping, checklist form | ✔ |
| Validity status, register rows, Team ERM register | ✔ |
| BORG/SORG dashboard and report consistency | ✔ |
| Approval workflow, downloads & encryption, upload safety, exports & limits, audit log, lockout, sessions, user/division management, SQL counting, pagination, query counts | ✔ |
| Notification command, MySQL-specific behaviour | ✘ |

---

## 14. Operations

### Scheduled task — expiry notifications

Create a Windows Task Scheduler task:

| Setting | Value |
|---|---|
| Trigger | Daily, 08:00 |
| Program | `<project>\.venv\Scripts\python.exe` |
| Arguments | `manage.py send_expiry_notifications` |
| Start in | `<project>` folder |

The job matches the **exact** day 30 days ahead, so it must run every day.

### Backups

Back up together, and store away from the application server:

1. The database (`db.sqlite3`, or a MySQL dump).
2. `storage/` (uploaded PDFs).
3. `.env`, and separately the encryption key.

### Do not ship in release ZIPs

`.env`, `db.sqlite3`, `storage/`, `.venv/`, `DEV_CREDENTIALS.md`.

---

## 15. Production deployment checklist

The full step-by-step guide with scripts is in **[deploy/README.md](deploy/README.md)**.

| # | Item | Status |
|---|---|:-:|
| 1 | Organisation-approved Windows Server and MySQL versions confirmed with IDLC IT | ☐ |
| 2 | MySQL database and least-privilege user created; `DB_ENGINE=mysql` | ☐ |
| 3 | New `DJANGO_SECRET_KEY`; `DJANGO_DEBUG=False`; real `DJANGO_ALLOWED_HOSTS` | ☐ |
| 4 | WSGI server (e.g. waitress) behind IIS or a reverse proxy — never `runserver` | ☐ |
| 5 | HTTPS certificate; enable `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, HSTS, `CSRF_TRUSTED_ORIGINS` | ☐ |
| 6 | `python manage.py collectstatic`; static files served by the web server | ☐ |
| 7 | `storage/` outside the web root, with restricted file permissions | ☐ |
| 8 | Encryption key generated, stored securely, attachments encrypted on a schedule | ☐ |
| 9 | Daily `send_expiry_notifications` task | ☐ |
| 10 | Centralised logging (`LOGGING` setting) and session timeout | ☐ |
| 11 | SMTP configured (when email features are built) | ☐ |
| 12 | Backup and restore tested | ☐ |
| 13 | Known issues 1–2 in [§16](#16-known-issues) fixed | ☑ (2026-12-10) |
| 14 | IT / Information Security approval and VAPT | ☐ |

---

## 16. Known issues

| # | Severity | Issue | Where |
|---|:-:|---|---|
| 1 | High | ✅ **Fixed 2026-12-10** — BORG/SORG register and dashboard show approved documents only | `documents/views.py:89-98` |
| 2 | High | ✅ **Fixed 2026-12-10** — approve/reject only from Pending, refused if changed since review or discontinued; edited approved documents need re-approval | `documents/views.py:682-713` |
| 3 | Medium | Dashboards (all statuses, per assignment) and reports (approved only) count differently, so totals do not match between screens | `dashboard/views.py`, `dashboard/reporting.py` |
| 4 | Medium | ✅ Fixed 2026-12-10 — 30/7/expired stages with catch-up; optional email | `send_expiry_notifications.py` |
| 5 | Medium | ✅ Fixed 2026-12-10 — uploads encrypted on save; run `encrypt_existing_attachments` once for older files | `documents/forms.py`, views |
| 6 | Medium | **Partly fixed 2026-12-10** — per-document queries removed from reports, Unique List and BORG/SORG dashboard (−92% queries) and long lists paginated; admin/UORM dashboard counters still need SQL aggregation | `dashboard/` |
| 7 | Medium | ✅ Fixed 2026-12-10 — audit log (see §6.15) | `accounts/views.py` |
| 8 | Low | ✅ Fixed 2026-12-10 — Remove option on Edit | `documents/forms.py` |
| 9 | Low | ✅ Fixed 2026-12-10 | `accounts/views.py:119` |
| 10 | Low | ✅ Fixed 2026-12-10 — returns 403 | `accounts/views.py` |
| 11 | Low | ✅ Fixed 2026-12-10 — label now "One-off Document" | `documents/models.py:22` |
| 12 | Low | ✅ Fixed 2026-12-10 | `accounts/models.py:31-36` |
| 13 | Low | ✅ Fixed 2026-12-10 — 112/112 tests pass | see [§13](#13-testing) |

---

## 17. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `.venv\Scripts\Activate.ps1` cannot be loaded | PowerShell execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `.venv` from a ZIP does not work | Virtual environments contain absolute paths to the original PC | Delete it and recreate (§3) |
| "Your models have changes not reflected in a migration" | Role label change (issue 12) | Harmless; or run `makemigrations accounts` and `migrate` |
| BORG/SORG user sees "Division assignment pending" | No active division assigned | User Management → Assign Division |
| Download returns 403 "decryption key is not configured" | Attachment is encrypted, key missing | Put the original key in `PORR_ATTACHMENT_ENCRYPTION_KEY` |
| Report page shows no data | No report type selected, or *Details* without a status | Choose a report type (and a status for Details) |
| Cannot log in | Wrong CIF/password or inactive account | `manage.py changepassword <CIF>`; enable in User Management |
| `mysqlclient` fails to install | Missing MySQL client build tools | Use a pre-built wheel or the approved build process; SQLite does not need it |
| Admin asked for a 6-digit code but has no app set up / lost phone | Two-factor sign-in is required for PoRR Desk / Super Admin | Super Admin: `manage.py reset_mfa <CIF>`; on a developer machine set `PORR_MFA_REQUIRED_ROLES=` in `.env` |
| A page's buttons stop working after a template change | Inline script / `onclick=` blocked by the Content Security Policy | Put JavaScript in `static/js/` and use `data-*` attributes (see `static/js/common.js`); the CSP test lists offenders |

---

## 18. Version history

| Version | Changes |
|---|---|
| Phase 1 | Django foundation, CIF login, companies/departments, roles, user creation, dashboard |
| Phase 2 | Document submission, One-off/Common, PDF upload, approval/rejection, protected download |
| Division Head v1.0 | BORG/SORG role, divisions, department mapping, division dashboard and reports, audit events |
| v1.0.1 | Department checklist with search on the division form |
| v1.0.2 | Registration form without division field; division assigned from User Management |
| v1.1.3 | Aging column, N/A validity, attachment encryption commands, expiry notifications, report filters, change password, UORM Common department selection |
| v1.1.4 | Report page UI: compact 4-column filters, five summary cards in one row |
| 2026-12-10 | Local setup on this machine; documentation, architecture and memory files added |
| 2026-12-10 (security) | Phase 0: safe DEBUG/SECRET_KEY defaults, new secret key, sessions cleared, `.gitignore` hardened. Phase 1: login lockout (django-axes), approval-workflow guards and re-approval after edit, UORM own-department rule, BORG/SORG approved-only, discontinued-PDF block and role allow-list, safe URL parameter parsing, Excel formula-injection protection, N+1 query removal, pagination. See [SECURITY_PERFORMANCE_ASSESSMENT.md](SECURITY_PERFORMANCE_ASSESSMENT.md) |
| 2026-12-10 (Phase 2) | Audit log, PDF encryption on upload, upload limits and PDF scanning, session timeout, HTTPS switch, security logging, export limits, SQL dashboards, forced first-login password change, dependency lock file, production deployment kit (`deploy/`), all tests passing |
| 2026-12-10 (Phase 3) | Two-factor sign-in for admins, Content Security Policy with self-hosted assets, improved expiry notifications with email, attachment removal, all-or-nothing saves, CI workflow, load-test kit |
| 2026-12-10 (usability) | PDFs open for reading in a new browser tab instead of always downloading; Download link kept |
