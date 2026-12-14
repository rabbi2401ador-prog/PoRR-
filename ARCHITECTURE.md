# IDLC PoRR — Architecture

> How the Policy Risk Register (PoRR) is put together: its components, how they connect,
> and how data moves through the system for every major workflow.
>
> Diagrams use **Mermaid**. They render on GitHub/GitLab and in VS Code with the
> *Markdown Preview Mermaid Support* extension.

**Companion files:** [DOCUMENTATION.md](DOCUMENTATION.md) (features, roles, how-to) ·
[MEMORY.md](MEMORY.md) (current status and next steps)

---

## Contents

1. [System at a glance](#1-system-at-a-glance)
2. [Runtime components](#2-runtime-components)
3. [Code layout — Django apps and their responsibilities](#3-code-layout--django-apps-and-their-responsibilities)
4. [Data model](#4-data-model)
5. [Request lifecycle](#5-request-lifecycle)
6. [Access control model](#6-access-control-model)
7. [Data flows](#7-data-flows)
   - 7.1 [Login](#71-login)
   - 7.2 [Document submission → approval](#72-document-submission--approval)
   - 7.3 [Document lifecycle (state machine)](#73-document-lifecycle-state-machine)
   - 7.4 [Attachment upload and download](#74-attachment-upload-and-download)
   - 7.5 [Reporting and exports](#75-reporting-and-exports)
   - 7.6 [Expiry notifications](#76-expiry-notifications)
   - 7.7 [User and organisation administration](#77-user-and-organisation-administration)
8. [Validity status — how a document is classified](#8-validity-status--how-a-document-is-classified)
9. [Configuration and environments](#9-configuration-and-environments)
10. [Deployment topology](#10-deployment-topology)
11. [Architectural risks and technical debt](#11-architectural-risks-and-technical-debt)

---

## 1. System at a glance

PoRR is a **server-rendered Django 5.2 monolith**. There is no separate front-end application
and no public API: every page is an HTML template rendered on the server, and every action is a
form POST protected by Django's session authentication and CSRF middleware.

```mermaid
flowchart LR
    U["Browser<br/>(IDLC staff)"] -- "HTTPS / HTTP<br/>session cookie + CSRF" --> W["Django 5.2 app<br/>porr_project"]
    W -- "ORM" --> DB[("Database<br/>SQLite (dev) / MySQL (prod)")]
    W -- "read / write PDFs" --> FS[("File storage<br/>storage/porr/&lt;doc_id&gt;/")]
    W -- "build files" --> X["Exports<br/>Excel · PDF · PNG"]
    S["Windows Task Scheduler<br/>daily ~08:00"] -- "manage.py send_expiry_notifications" --> W
    ENV[".env file"] -.->|secrets and settings| W
```

| Concern | Technology |
|---|---|
| Language / runtime | Python 3.12 (3.11+ supported) |
| Web framework | Django 5.2 (`django.contrib.auth`, sessions, messages, admin, staticfiles) |
| Database | SQLite in development; MySQL via `mysqlclient` in production (`DB_ENGINE=mysql`) |
| Excel export | `openpyxl` |
| PDF export | `reportlab` |
| PNG export | `PyMuPDF` (renders the PDF) + `Pillow` (stitches pages) |
| Attachment encryption | `cryptography` (Fernet, AES-128-CBC + HMAC) — optional, applied by command |
| Configuration | `python-dotenv` loads `.env` |
| UI | Django templates + inline CSS/JS in `templates/base.html` |

---

## 2. Runtime components

```mermaid
flowchart TB
    subgraph Client
        B[Web browser]
    end

    subgraph Server["Application server (Windows)"]
        direction TB
        MW["Django middleware<br/>Security · Session · CSRF · Auth · Messages · Clickjacking"]
        URL["URL router<br/>porr_project/urls.py (31 routes)"]
        subgraph Apps["Django apps"]
            ACC[accounts]
            ORG[organization]
            DOC[documents]
            DSH[dashboard]
        end
        CP["Context processors<br/>notifications · approval-queue count"]
        TPL["Templates<br/>templates/**"]
        CMD["Management commands<br/>seed · notify · encrypt · keygen · move-SFD"]
    end

    subgraph Data
        DB[("SQL database")]
        ST[("storage/porr — PDF files")]
        SF[("static/ — logo")]
    end

    B --> MW --> URL --> Apps
    Apps --> TPL
    CP --> TPL
    TPL --> B
    Apps <--> DB
    DOC <--> ST
    DSH --> DB
    CMD --> DB
    CMD --> ST
    B -.->|static files| SF
```

| Component | Responsibility |
|---|---|
| Middleware stack | In order: security headers (CSP, Permissions-Policy), per-request memo, session, CSRF, authentication, OTP (two-factor state), upload-size limit (413), messages, two-factor enforcement, forced password change, clickjacking, login lockout (django-axes) |
| URL router | A single flat `urlpatterns` list in `porr_project/urls.py`; apps have no `urls.py` of their own |
| Views | Function-based views decorated with `@login_required`; role checks are done inside each view |
| Context processors | Inject the expiry-notification banner data (UORM, BORG/SORG) and the pending-approval badge count (PoRR Desk, Super Admin) into every page |
| Templates | `base.html` holds the sidebar navigation, which changes per role |
| Management commands | Operational jobs run from the command line or a scheduler |

---

## 3. Code layout — Django apps and their responsibilities

```mermaid
flowchart LR
    ORG["organization<br/>Company · Division · Department<br/>OrganizationAuditEvent"]
    ACC["accounts<br/>User (CIF login) · roles<br/>RolePermissionSettings"]
    DOC["documents<br/>Document · DocumentDepartment<br/>DocumentAttachment"]
    DSH["dashboard<br/>dashboards · reporting.py<br/>ExpiryNotification"]
    AUD["audit<br/>AuditEvent (append-only)<br/>Audit Log page"]

    ACC -- "User.company / department / division" --> ORG
    DOC -- "Document.company / departments" --> ORG
    DOC -- "submitted_by / reviewed_by / discontinued_by" --> ACC
    DSH -- "reads documents" --> DOC
    DSH -- "scopes by role, division" --> ACC
    DSH -- "groups by company, department" --> ORG
    DOC -- "reads RolePermissionSettings" --> ACC
    DOC -- "records actions" --> AUD
    ACC -- "records actions" --> AUD
    ORG -- "records actions" --> AUD
```

Dependency direction: **organization** is the foundation (no dependencies), **accounts** builds on
it, **documents** builds on both, and **dashboard** reads from all three.

| App | Models | Main modules | Purpose |
|---|---|---|---|
| `organization` | `Company`, `Division`, `Department`, `OrganizationAuditEvent` | `views.py` (BORG/SORG management), `seed_master_data`, `move_sfd_department_to_idlc_il` | Organisational master data: 4 companies, departments, divisions (BORG/SORG) and their department mapping |
| `accounts` | `User`, `RolePermissionSettings` | `views.py` (login, user registration, user management, role permissions, division assignment) | Identity, CIF-number login, the five roles, system-wide visibility switches |
| `documents` | `Document`, `DocumentDepartment`, `DocumentAttachment` | `views.py` (register, submit, edit, approve/reject, discontinue, download, register exports), `forms.py` | The policy document register and its approval workflow |
| `dashboard` | `ExpiryNotification` | `views.py` (role dashboards), `reporting.py` (reports + exports, unique document list), `send_expiry_notifications` | Dashboards, management reporting, expiry alerts |
| `audit` | `AuditEvent` | `services.py` (`record`, `diff`), `signals.py` (sign-in/out), `views.py` (Audit Log page) | Append-only trail of security and compliance actions; UPDATE/DELETE blocked by database triggers |
| `porr_project` | — | `settings.py`, `urls.py`, `wsgi.py`, `asgi.py` | Project configuration and routing |

---

## 4. Data model

```mermaid
erDiagram
    COMPANY ||--o{ DIVISION : "has"
    COMPANY ||--o{ DEPARTMENT : "has"
    DIVISION |o--o{ DEPARTMENT : "maps (BORG/SORG)"
    COMPANY |o--o{ USER : "employs"
    DEPARTMENT |o--o{ USER : "belongs to"
    DIVISION |o--o{ USER : "headed by (DIVISION_HEAD)"
    COMPANY ||--o{ DOCUMENT : "owns"
    DOCUMENT ||--|{ DOCUMENT_DEPARTMENT : "assigned to"
    DEPARTMENT ||--o{ DOCUMENT_DEPARTMENT : "receives"
    DOCUMENT ||--o{ DOCUMENT_ATTACHMENT : "has (max 2 PDFs)"
    USER ||--o{ DOCUMENT : "submits / reviews / discontinues"
    USER ||--o{ EXPIRY_NOTIFICATION : "receives"
    DOCUMENT ||--o{ EXPIRY_NOTIFICATION : "triggers"
    USER ||--o{ ORGANIZATION_AUDIT_EVENT : "performs"
    USER |o--o{ AUDIT_EVENT : "performs"
    USER |o--o{ ROLE_PERMISSION_SETTINGS : "last updated"

    COMPANY {
        int id PK
        string code UK "FPLC, SL, IL, AML"
        string name
        bool is_active
    }
    DIVISION {
        int id PK
        int company_id FK
        string name "unique per company"
        string code
        bool is_active
    }
    DEPARTMENT {
        int id PK
        int company_id FK
        int division_id FK "nullable"
        string code "unique per company"
        string name
        bool is_active
    }
    USER {
        int id PK
        string cif_number UK "login id"
        string email UK
        string role "UORM, HOD, DIVISION_HEAD, ADMIN, SUPER_ADMIN"
        int company_id FK
        int department_id FK
        int division_id FK
        bool is_active
    }
    DOCUMENT {
        int id PK
        int company_id FK
        string document_type "7 types"
        string name
        string criteria "ONE_OFF or COMMON"
        string version_number
        string policy_owner
        string final_approval_authority
        date approval_date
        string validity_mode "MANUAL, TWO_YEARS, NA"
        date validity_date
        string workflow_status "PENDING, APPROVED, REJECTED"
        text rejection_reason
        bool is_discontinued
        bool is_deleted
    }
    DOCUMENT_DEPARTMENT {
        int document_id FK
        int department_id FK
    }
    DOCUMENT_ATTACHMENT {
        int id PK
        int document_id FK
        string file "porr/doc_id/uuid.pdf"
        bool is_encrypted
        string original_name
        bigint size_bytes
    }
    EXPIRY_NOTIFICATION {
        int id PK
        int recipient_id FK
        int document_id FK
        date expiry_date
        string message
        bool is_dismissed
    }
    ROLE_PERMISSION_SETTINGS {
        int id PK "singleton, pk=1"
        bool team_erm_global_read
        bool team_erm_report_download
        bool borg_sorg_global_read
        bool borg_sorg_report_download
    }
    AUDIT_EVENT {
        bigint id PK
        datetime created_at
        int actor_id FK "PROTECT"
        string actor_cif "snapshot"
        string action "LOGIN, DOCUMENT_APPROVE, ..."
        string object_type
        string object_id
        json changes "before / after"
        string ip_address
    }
    ORGANIZATION_AUDIT_EVENT {
        int id PK
        int actor_id FK
        string action
        string object_type
        bigint object_id
        text description
    }
```

### Integrity rules enforced in code

| Rule | Where |
|---|---|
| UORM and HoD users must have a company **and** a department | `User.save()` — `accounts/models.py:59` |
| A user's department must belong to the user's company | `User.save()` — `accounts/models.py:71` |
| Only DIVISION_HEAD users may hold a division; their company is copied from the division and their department is cleared | `User.save()` — `accounts/models.py:61-70` |
| A department's division must be in the same company | `Department.save()` — `organization/models.py:67` |
| A document's departments must be in the document's company | `DocumentSubmissionForm.clean()` — `documents/forms.py:133` |
| ONE_OFF → exactly 1 department; COMMON → at least 2 | `documents/forms.py:135-137` |
| Validity date cannot be earlier than approval date | `Document.clean()` and the form |
| One notification per (recipient, document, expiry date) | DB unique constraint on `ExpiryNotification` |
| Deleting a referenced company, department, division or user is blocked | `on_delete=PROTECT` on all master-data and user FKs |

---

## 5. Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant M as Middleware
    participant R as urls.py
    participant V as View (function)
    participant P as Permission helpers
    participant O as ORM / DB
    participant C as Context processors
    participant T as Template

    B->>M: GET/POST + session cookie (+ CSRF token on POST)
    M->>M: Security headers, session load, CSRF check, attach request.user
    M->>R: resolve path
    R->>V: call view(request, **kwargs)
    V->>V: @login_required → redirect to "/" if anonymous
    V->>P: role check (is_admin, visible_documents, RolePermissionSettings)
    alt not allowed
        P-->>B: 403 PermissionDenied / 404
    end
    V->>O: query / save
    O-->>V: model instances
    V->>T: render(template, context)
    C->>T: + porr_notifications, approval_queue_count
    T-->>B: HTML (or file response for exports/downloads)
```

There are no class-based views, no REST API and no asynchronous workers. File exports
(Excel/PDF/PNG) are built **synchronously** inside the request.

---

## 6. Access control model

Access is decided in two layers:

1. **Role** (`User.role`) — fixed per user, set by PoRR Desk / Super Admin.
2. **Role permission switches** (`RolePermissionSettings`, a single row edited at
   *Role & Permission Management*) — widen or narrow what Team ERM and BORG/SORG can see.

```mermaid
flowchart TD
    REQ["Request to view documents"] --> ROLE{User.role}
    ROLE -- "ADMIN / SUPER_ADMIN<br/>(PoRR Desk)" --> ALL["All companies & departments"]
    ROLE -- "UORM" --> OWN["Own company + own department only"]
    ROLE -- "HOD (Team ERM)" --> TERM{"team_erm_global_read?"}
    TERM -- yes --> ALLRO["All documents, read-only"]
    TERM -- no --> DENY1["403"]
    ROLE -- "DIVISION_HEAD (BORG/SORG)" --> DIVQ{"borg_sorg_global_read?"}
    DIVQ -- yes --> ALLRO2["All documents, read-only"]
    DIVQ -- no --> HASDIV{"Division assigned<br/>and active?"}
    HASDIV -- yes --> DIVSCOPE["Active departments<br/>mapped to their division"]
    HASDIV -- no --> PEND["'Division assignment pending' page"]
```

### Role capability matrix

| Capability | UORM | Team ERM (HOD) | BORG/SORG (DIVISION_HEAD) | PoRR Desk (ADMIN) | Super Admin |
|---|:-:|:-:|:-:|:-:|:-:|
| Dashboard | Own dept | All companies | Own division | All, per company | All, per company |
| Document Register | Own dept (approved + own submissions) | All approved *(switch)* | Division scope *(switch)* | All approved | All approved |
| Register export (Excel/PDF) | — | ✔ *(switch)* | — | — | — |
| Submit document | ✔ → Pending | — | — | ✔ → auto-Approved | ✔ → auto-Approved |
| Edit document | Own Pending/Rejected | — | — | Any | Any |
| Approve / reject | — | — | — | ✔ | ✔ |
| Discontinue / reinstate | — | — | — | ✔ | ✔ |
| Download PDF attachment | Own dept, approved or own | — | — | ✔ | ✔ |
| Report Download | Own dept | — | Division scope *(switch)* | ✔ | ✔ |
| Unique Document List | — | ✔ *(switch)* | ✔ *(switch)* | ✔ | ✔ |
| Expiry notifications | ✔ | — | ✔ | — | — |
| User registration / management | — | — | — | ✔ (not Admin/Super Admin accounts) | ✔ |
| Role & permission settings | — | — | — | ✔ | ✔ |
| BORG/SORG (division) management | — | — | — | ✔ | ✔ |
| Django admin (`/admin/`) | — | — | — | — | ✔ (`is_staff`) |

*(switch)* = controlled by `RolePermissionSettings`. Defaults: Team ERM global read **on**,
Team ERM report download **on**, BORG/SORG global read **off**, BORG/SORG report download **on**.

---

## 7. Data flows

### 7.1 Login

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant L as login_view ("/")
    participant A as Django auth (ModelBackend)
    participant DB as accounts_user
    participant D as dashboard view

    U->>L: POST CIF number + password
    L->>A: authenticate(request, cif_number, password)
    A->>A: django-axes: is this CIF + IP locked?<br/>(5 failures → 15-minute lock)
    A->>DB: SELECT user WHERE cif_number = ?
    DB-->>A: user + password hash
    A-->>L: user (or None)
    alt valid and active
        L->>L: login() → session created
        L-->>U: 302 → /dashboard/
        U->>D: GET /dashboard/
        D-->>U: role-specific dashboard
    else locked out
        A-->>U: 429 "Too many failed sign-in attempts"
    else invalid
        A->>A: axes records the failure
        L-->>U: login page + error message
    end
```

### 7.2 Document submission → approval

```mermaid
sequenceDiagram
    autonumber
    actor UO as UORM user
    participant F as document_create
    participant FM as DocumentSubmissionForm
    participant DB as Database
    participant FS as storage/porr
    actor AD as PoRR Desk (Admin)
    participant Q as approval_queue / review
    participant AP as document_approve / document_reject

    UO->>F: POST form + up to 2 PDFs
    F->>FM: validate
    FM->>FM: company fixed to user's company<br/>ONE_OFF → user's own department<br/>COMMON → ≥ 2 departments<br/>PDF magic bytes, ≤ 25 MB total<br/>validity mode rules
    FM-->>F: cleaned data
    F->>DB: INSERT Document (workflow_status = PENDING)
    F->>DB: INSERT DocumentDepartment rows
    F->>FS: write porr/doc_id/uuid.pdf
    F->>DB: INSERT DocumentAttachment rows
    F-->>UO: "sent to Admin for review"

    Note over AD,Q: Sidebar badge shows pending count<br/>(approval_queue_count context processor)
    AD->>Q: open Approval Queue → Review
    alt approve
        AD->>AP: POST approve
        AP->>DB: status = APPROVED, reviewed_by, reviewed_at
    else reject
        AD->>AP: POST reject + mandatory reason
        AP->>DB: status = REJECTED, rejection_reason
        UO->>F: edit & resubmit (document_edit)
        F->>DB: status = PENDING, reason cleared
    end
```

When **PoRR Desk or Super Admin** creates a document, it skips the queue and is saved directly
as `APPROVED` with themselves as reviewer.

### 7.3 Document lifecycle (state machine)

```mermaid
stateDiagram-v2
    [*] --> PENDING: UORM submits
    [*] --> APPROVED: Admin / Super Admin creates
    PENDING --> APPROVED: Admin approves
    PENDING --> REJECTED: Admin rejects (reason required)
    REJECTED --> PENDING: Submitter edits and resubmits
    PENDING --> PENDING: Submitter edits
    APPROVED --> PENDING: Admin edits (must be re-approved)

    state "Flags (independent of status)" as Flags {
        Active --> Discontinued: Admin discontinues
        Discontinued --> Active: Admin reinstates
    }
```

* `workflow_status` is the approval state. Approve/reject are accepted **only from `PENDING`**,
  only for non-discontinued documents, and only if the document has not changed since the
  reviewer opened it (optimistic lock on `updated_at`). Discontinued documents cannot be edited.
* `is_discontinued` is a separate flag. A discontinued document disappears from registers,
  dashboards, reports and notifications, and is listed under **Discontinued List**.
* `is_deleted` (soft delete) exists in the schema and is filtered everywhere, but **no screen
  sets it yet**.

### 7.4 Attachment upload and download

```mermaid
flowchart TD
    subgraph Upload
        U1["Browser uploads PDF(s)"] --> V1{"Validation<br/>.pdf extension<br/>starts with %PDF-<br/>≤ 2 files<br/>≤ 25 MB combined"}
        V1 -- fail --> E1["Form error"]
        V1 -- pass --> W1["Save to MEDIA_ROOT<br/>storage/porr/&lt;doc_id&gt;/&lt;uuid4&gt;.pdf"]
        W1 --> R1["DocumentAttachment row<br/>is_encrypted = False"]
    end

    subgraph Optional["Optional at-rest encryption (manual)"]
        K1["manage.py generate_attachment_key"] --> K2["PORR_ATTACHMENT_ENCRYPTION_KEY in .env"]
        K2 --> K3["manage.py encrypt_existing_attachments"]
        K3 --> K4["Fernet-encrypt each plain file<br/>→ &lt;uuid&gt;.enc, is_encrypted = True"]
    end

    subgraph Download["Download — /attachments/&lt;pk&gt;/download/"]
        D1["Request"] --> D2{"Role check"}
        D2 -- "Team ERM / BORG-SORG" --> D403["403"]
        D2 -- "UORM: not own dept,<br/>or not approved and not own" --> D403
        D2 -- "allowed" --> D3{"is_encrypted?"}
        D3 -- no --> D4["Stream file"]
        D3 -- yes --> D5{"Key configured?"}
        D5 -- no --> D403
        D5 -- yes --> D6["Decrypt in memory"] --> D4
        D4 --> D7["application/pdf<br/>Content-Disposition: attachment<br/>X-Content-Type-Options: nosniff"]
    end
```

Files live **outside** `static/` and there is no `MEDIA_URL` route, so the only way to read
an attachment over HTTP is through the permission-checked download view.

### 7.5 Reporting and exports

```mermaid
flowchart LR
    REQ["GET /reports/<br/>report_type · company · department<br/>document_type · status<br/>from_date · to_date<br/>format = xlsx / pdf / png"] --> AF

    subgraph reporting.py
        AF["_apply_filters<br/>role scope + permission switches<br/>+ filter parsing"] --> BQ["_base_queryset<br/>APPROVED, not deleted,<br/>not discontinued"]
        BQ --> EX["_expand_department_assignments<br/>1 row per document × department"]
        EX --> SUM["_build_summary<br/>valid / expired / NA / not-set,<br/>percentages, per-category"]
        EX --> SEC["_build_scoped_company_sections<br/>company → category → unit rows"]
    end

    SUM --> OUT{format}
    SEC --> OUT
    OUT -- none --> H["HTML<br/>dashboard/reports.html"]
    OUT -- xlsx --> XL["openpyxl<br/>PoRR_Report.xlsx"]
    OUT -- pdf --> PD["reportlab A4 landscape<br/>PoRR_Report.pdf"]
    OUT -- png --> PN["PDF → PyMuPDF → Pillow<br/>PoRR_Report.png"]
```

Report sections (`report_type[]`): **overall** (admins only), **category**, **unit** (needs
departments), **details** (needs a status filter). The Unique Document List
(`/documents/unique/`) follows the same pattern with one row per unique approved document.
The Document Register has its own Excel/PDF export for Team ERM.

### 7.6 Expiry notifications

```mermaid
sequenceDiagram
    autonumber
    participant TS as Windows Task Scheduler (daily ~08:00)
    participant C as send_expiry_notifications
    participant DB as Database
    actor UO as UORM / BORG-SORG user
    participant CP as porr_notifications context processor
    participant DV as dismiss_expiry_notification

    TS->>C: python manage.py send_expiry_notifications
    C->>DB: documents APPROVED, active, validity_mode ≠ NA,<br/>expiring within 30 days or expired within 30 days
    loop each document
        C->>DB: recipients = active UORM users in its departments<br/>+ active BORG/SORG heads of the divisions owning them
        C->>DB: get_or_create ExpiryNotification per stage<br/>(30-day, 7-day, expired - idempotent)
    end
    opt SMTP configured
        C->>UO: one summary email per recipient
    end
    UO->>CP: any page load
    CP->>DB: up to 20 undismissed notifications
    CP-->>UO: banner on /dashboard/
    UO->>DV: POST "Close"
    DV->>DB: is_dismissed = True
```

Date **windows** mean a missed run is caught up next day. Email is sent only when SMTP is configured.

### 7.7 User and organisation administration

```mermaid
flowchart TD
    A["PoRR Desk / Super Admin"] --> CU["User Registration<br/>/users/new/"]
    A --> UM["User Management<br/>/users/ — activate / deactivate"]
    A --> RP["Role & Permission Management<br/>/users/role-permissions/"]
    A --> DM["BORG/SORG Management<br/>/organization/divisions/"]
    A --> AD["Django admin /admin/<br/>(Super Admin)"]

    CU -- "role, company, department<br/>(AJAX: /users/departments/)" --> USR[("User")]
    UM --> USR
    UM -- "assign division" --> AS["/users/&lt;pk&gt;/assign-division/"] --> USR
    RP --> RPS[("RolePermissionSettings pk=1")]
    DM -- "create / edit / toggle<br/>map departments" --> DIV[("Division + Department.division")]
    DM --> AUD[("OrganizationAuditEvent")]
    AS --> AUD
```

| Rule | Detail |
|---|---|
| Who may create PoRR Desk / Super Admin accounts | Only a **Super Admin** (`accounts/views.py:36-38`) |
| Who may enable/disable PoRR Desk accounts | Only a **Super Admin**; nobody can disable their own account |
| BORG/SORG onboarding | Two steps: register the user with a company only → *Assign Division* from User Management. Company is then copied from the division and department cleared |
| One division per department | A department can be mapped to only one division at a time (`organization/forms.py`) |
| Deactivating a division | Also deactivates its BORG/SORG head accounts; reactivating does **not** re-enable them |
| Audited actions (`OrganizationAuditEvent`) | `DIVISION_CREATE`, `DIVISION_MAPPING_UPDATE`, `DIVISION_STATUS_CHANGE`, `DIVISION_HEAD_ASSIGNMENT` |
| Not audited | User creation, enable/disable, role-permission changes, password changes, login/logout, document approvals (only the `reviewed_by/at` fields record those) |
| Unauthorised access to admin screens | `user_passes_test` redirects to the login page rather than returning 403 |

---

## 8. Validity status — how a document is classified

The same rule is used by dashboards, registers and reports
(`Document.validity_status` in `documents/models.py:75`, duplicated as `_validity_status` in
`dashboard/reporting.py:31`).

```mermaid
flowchart TD
    S["Document"] --> A{"workflow_status<br/>= APPROVED?"}
    A -- no --> P["PENDING / REJECTED"]
    A -- yes --> B{"validity_mode = NA?"}
    B -- yes --> NA["NA"]
    B -- no --> C{"validity_date set?"}
    C -- no --> NS["NOT_SET"]
    C -- yes --> D{"validity_date < today?"}
    D -- yes --> EXP["EXPIRED"]
    D -- no --> VAL["VALID<br/>(expiry day itself is still valid)"]
```

| Validity mode | Validity date |
|---|---|
| `MANUAL` | Entered by the user; required; must be ≥ approval date |
| `TWO_YEARS` | Approval date + 2 years, calculated by the form (approval date required) |
| `NA` | Always empty — the document never expires |

---

## 9. Configuration and environments

All configuration is read from `.env` by `porr_project/settings.py`.

| Variable | Purpose | Development value |
|---|---|---|
| `DJANGO_SECRET_KEY` | Session/CSRF signing | dev value in `.env` |
| `DJANGO_DEBUG` | Debug pages, static serving | `True` |
| `DJANGO_ALLOWED_HOSTS` | Host header allow-list | `127.0.0.1,localhost` |
| `DB_ENGINE` | `sqlite` or `mysql` | `sqlite` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | MySQL connection (`utf8mb4`, `CONN_MAX_AGE=60`) | unused |
| `PORR_ATTACHMENT_ENCRYPTION_KEY` | Fernet key for encrypted attachments | not set |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | SMTP (reserved for a later phase) | empty |

Fixed settings: time zone `Asia/Dhaka`, language `en-gb`, `AUTH_USER_MODEL = accounts.User`,
`MEDIA_ROOT = storage/`, `STATIC_ROOT = staticfiles/`, `X_FRAME_OPTIONS = DENY`,
HttpOnly session and CSRF cookies, `SECURE_CONTENT_TYPE_NOSNIFF`, referrer policy `same-origin`.

---

## 10. Deployment topology

### Development (this machine)

```mermaid
flowchart LR
    B["Browser"] --> RS["manage.py runserver<br/>127.0.0.1:8000"]
    RS --> SQ[("db.sqlite3")]
    RS --> FS[("storage/porr")]
```

### Target production — deployment kit in [deploy/](deploy/README.md)

```mermaid
flowchart LR
    B["Staff browsers<br/>(IDLC network)"] -- HTTPS --> RP["IIS / reverse proxy<br/>TLS termination"]
    RP --> APP["WSGI server<br/>(e.g. waitress)<br/>porr_project.wsgi"]
    RP -- "/static/" --> STA[("staticfiles/<br/>collectstatic")]
    APP --> MY[("MySQL<br/>least-privilege account")]
    APP --> FS[("Attachment storage<br/>outside web root")]
    TS["Task Scheduler"] --> CMD["send_expiry_notifications"] --> MY
    BK["Backup job"] --> MY
    BK --> FS
```

Production prerequisites listed in the README: approved WSGI hosting (never `runserver`),
HTTPS with `SECURE_*` / secure cookies enabled, SMTP, centralised logging, backups stored
separately, IT/InfoSec approval and VAPT.

---

## 10a. Security layers (after the 2026-12-10 remediation)

| Layer | Control |
|---|---|
| Transport | HTTPS redirect, HSTS, secure cookies (`DJANGO_HTTPS=True`); IIS terminates TLS |
| Browser | Content-Security-Policy (scripts only from PoRR), Permissions-Policy, X-Frame-Options DENY, nosniff, same-origin referrer |
| Sign-in | CIF + password (12+ chars, PBKDF2) → lockout after 5 failures → authenticator code for PoRR Desk / Super Admin → forced change of admin-set passwords → 30-min idle timeout |
| Authorisation | Role allow-lists, `admin_required` (403), object scoping per role, workflow state guards with optimistic locking |
| Input | Safe ID/date parsing, 26 MB / 2-file upload cap, PDF active-content rejection, formula-safe Excel, escaped PDF markup |
| Data at rest | Fernet-encrypted PDFs (key rotation), uploads outside the web root, MySQL least-privilege accounts |
| Accountability | Append-only audit log (app + database triggers), security log file |
| Supply chain | Hash-pinned `requirements.lock`, pip-audit, Bandit and tests in CI |

## 11. Architectural risks and technical debt

| # | Area | Finding | Impact |
|---|---|---|---|
| 1 | Access control | ✅ **Fixed 2026-12-10 (Phase 1)** — BORG/SORG register and dashboard now show `APPROVED` only. *(Was: drafts visible to division heads.)* | Division heads can see other users' pending and rejected submissions |
| 2 | Workflow | ✅ **Fixed 2026-12-10 (Phase 1)** — approve/reject guarded (pending only, unchanged since review, not discontinued); edits to approved documents need re-approval. | An approved document can be rejected (and vice versa) without resubmission |
| 3 | Consistency | Dashboards for Team ERM, BORG/SORG and admins count **all** workflow states per department assignment; reports count **approved only**; the UORM dashboard counts unique approved documents | Totals differ between screens, and dashboard totals ≠ sum of status buckets |
| 4 | Performance | ✅ **Fixed 2026-12-10** — N+1 removed, pagination, SQL aggregation for every dashboard (admin dashboard 4.1 s → 44 ms at 5,000 documents). | Pages and exports slow down as documents grow |
| 5 | Notifications | ✅ **Fixed 2026-12-10 (Phase 3)** — 30/7/expired stages with date windows; optional email. | A missed daily run means that document is never notified |
| 6 | Encryption | ✅ **Fixed 2026-12-10 (Phase 2)** — uploads encrypted on save (MultiFernet, key rotation command); production refuses to start without a key. | PDFs at rest are plain unless the command is run regularly |
| 7 | Data integrity | ✅ **Fixed 2026-12-10 (Phase 3)** — saves are atomic; attachments can be removed/replaced. | Partial records on failure; documents with 2 files cannot replace them |
| 8 | Soft delete | `is_deleted` exists but nothing sets it | Feature gap |
| 9 | Dates | ✅ **Fixed 2026-12-10 (Phase 2)** — `timezone.localdate()` everywhere. | Off-by-one-day risk if the server clock zone differs from `Asia/Dhaka` |
| 10 | Code hygiene | ✅ **Fixed 2026-12-10 (Phase 2)** — dead code removed, label typo fixed. | Maintenance cost |
| 11 | Tests | ✅ **Fixed 2026-12-10** — 135 automated tests, all passing, run on every push by the CI workflow; timing-sensitive tests made deterministic and isolated from the application cache. | CI signal is unreliable until fixed |
| 12 | Audit | ✅ **Fixed 2026-12-10 (Phase 2)** — `audit` app with append-only events and Audit Log page. | Weak traceability for a risk/compliance system |
| 13 | User management | ✅ **Fixed 2026-12-10 (Phase 2)** — clear message instead of HTTP 500. | HTTP 500 instead of a clear message |
| 14 | Deployment safety | ✅ **Fixed 2026-12-10 (Phase 2)** — DEBUG off by default, key required, HTTPS switch, idle timeout, logging. | Must be set before production |
| 15 | Migrations | ✅ **Fixed 2026-12-10 (Phase 2)** — migrations up to date. | Cosmetic, but keeps appearing as a pending change |
