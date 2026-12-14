# PoRR — Production Deployment Guide (Windows Server + IIS + MySQL)

Written for IDLC IT. Every step must also follow IDLC's own server, database and change-management
standards. The files in this folder are **templates to review**, not one-click installers.

```mermaid
flowchart LR
    U["Staff browsers"] -- HTTPS --> IIS["IIS + URL Rewrite + ARR<br/>TLS certificate, 26 MB upload cap"]
    IIS -- "/static/" --> ST[("staticfiles/")]
    IIS -- "127.0.0.1:8101..810N" --> W["waitress workers<br/>deploy/serve.py (x N)"]
    W --> DB[("MySQL 8<br/>porr_db")]
    W --> FS[("storage/ - encrypted PDFs")]
    W --> L[("logs/porr.log")]
    T["Task Scheduler<br/>daily 08:00"] --> N["send_expiry_notifications"] --> DB
```

## 1. Server preparation

| Item | Requirement |
|---|---|
| OS | Windows Server (IDLC-approved version) |
| Python | 3.12 (64-bit) |
| Web server | IIS with **URL Rewrite** and **Application Request Routing (ARR)** |
| Database | MySQL 8.x (IDLC-approved build) |
| Account | A non-administrator service account, e.g. `IDLC\svc-porr` |
| Folders | Project in e.g. `D:\apps\porr`. Service account: read on the project; write on `storage\`, `logs\`, `.cache\` |

## 2. Install the application

```powershell
cd D:\apps\porr                      # code from Git (git archive / clone) - never from a ZIP with .env or db.sqlite3
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock   # exact, verified versions
```

`requirements.lock` pins every package with checksums. Regenerate it only after testing an update.

## 3. Configure `.env` (on the server only — never in Git or a ZIP)

```ini
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<python -c "import secrets; print(secrets.token_urlsafe(50))">
DJANGO_ALLOWED_HOSTS=porr.idlc.local
DJANGO_CSRF_TRUSTED_ORIGINS=https://porr.idlc.local
DJANGO_HTTPS=True
DJANGO_HSTS_SECONDS=31536000
DB_ENGINE=mysql
DB_NAME=porr_db
DB_USER=porr_app
DB_PASSWORD=<runtime account password>
DB_HOST=127.0.0.1
DB_PORT=3306
PORR_ATTACHMENT_ENCRYPTION_KEY=<python manage.py generate_attachment_key>
SESSION_IDLE_TIMEOUT_MINUTES=30
PORR_MFA_REQUIRED_ROLES=ADMIN,SUPER_ADMIN
PORR_SITE_URL=https://porr.idlc.local
# SMTP relay (optional, enables notification emails):
EMAIL_HOST=
EMAIL_PORT=587
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=porr-noreply@idlc.local
```

* The application **refuses to start** with `DJANGO_DEBUG=False` if the secret key is weak or the
  attachment encryption key is missing.
* Store the **encryption key** in IDLC's secret store as well: encrypted PDFs cannot be recovered without it.
* `DJANGO_BEHIND_PROXY` is not needed when the workers are started with `--behind-proxy`
  (waitress then trusts `X-Forwarded-Proto`/`X-Forwarded-For` from IIS on 127.0.0.1).

## 4. Database

1. Review and run [`mysql/01_create_database.sql`](mysql/01_create_database.sql) as a MySQL administrator
   (creates `porr_db`, a **migration** account and a least-privilege **runtime** account).
2. Temporarily set `DB_USER=porr_migrate` in `.env`, then:
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py seed_master_data
   .\.venv\Scripts\python.exe manage.py createsuperuser
   ```
3. Set `DB_USER=porr_app` back.
4. Check: `.\.venv\Scripts\python.exe manage.py check --deploy` — expected remaining notes are only
   W005/W021 (HSTS sub-domains/preload), which IT decides on.

### Moving existing data from SQLite (if needed)

```powershell
# On the old installation (DB_ENGINE=sqlite):
.\.venv\Scripts\python.exe manage.py dumpdata --natural-foreign --natural-primary `
    --exclude contenttypes --exclude auth.permission --exclude sessions --exclude axes -o porr_data.json
# On the new server (after migrate, before seeding):
.\.venv\Scripts\python.exe manage.py loaddata porr_data.json
```
Copy `storage\` separately, then encrypt any plaintext PDFs:
`manage.py encrypt_existing_attachments --dry-run`, then without `--dry-run`. Delete `porr_data.json` afterwards — it contains personal data.

## 5. Static files

```powershell
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
```

## 6. Application workers and scheduled job

Review and run (elevated PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File deploy\windows\register_tasks.ps1 `
    -ProjectDir D:\apps\porr -Workers 4 -ServiceUser "IDLC\svc-porr"
```

This registers `PoRR-Worker-1..4` (waitress on 127.0.0.1:8101–8104, start at boot, restart on failure)
and `PoRR-ExpiryNotifications` (daily 08:00). **One worker ≈ one CPU core** of Python work.

## 7. IIS

1. Create the site with an HTTPS binding and the TLS certificate; physical path = project folder.
2. In ARR, create the server farm **`porr-farm`** with `127.0.0.1:8101…8104`; enable health checks.
3. Allow server variable `HTTP_X_FORWARDED_PROTO` for the site.
4. Copy [`iis/web.config`](iis/web.config) to the site root and review it (upload cap, hidden `storage`, static files).

## 8. Verification checklist

| # | Check | Expected |
|---|---|---|
| 1 | `https://porr.idlc.local/` | Login page over HTTPS; `http://` redirects to `https://` |
| 2 | Response headers | `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` |
| 3 | `https://porr.idlc.local/storage/...` | 404 (PDFs only via the app) |
| 4 | Upload a 30 MB file | Refused (413) |
| 5 | 5 wrong passwords | Sign-in locked for 15 minutes |
| 6 | Upload, then download a PDF | File on disk ends in `.enc`; download opens normally |
| 7 | Audit Log page | Shows the sign-ins and the upload/download above |
| 8 | `logs\porr.log` | Receives the lockout and any errors; ship to central logging |
| 9 | Task Scheduler | 4 workers running; notification task present |
| 10 | Backups | Nightly MySQL dump + `storage\` copy, stored separately; restore tested |
| 11 | Sign in as PoRR Desk | QR-code setup for the authenticator app, then a 6-digit code at every sign-in |
| 12 | Browser developer console on any page | No Content-Security-Policy errors |
| 13 | `manage.py send_expiry_notifications --dry-run` | Lists the notifications it would create |

## 9. Operations

| Task | Command / action |
|---|---|
| Unlock a CIF after failed sign-ins | `manage.py axes_reset_username <CIF>` |
| Lost authenticator phone | `manage.py reset_mfa <CIF>` (user sets it up again at next sign-in) |
| Rotate the PDF encryption key | `generate_attachment_key` → `.env` `PORR_ATTACHMENT_ENCRYPTION_KEY=<new>,<old>` → `rotate_attachment_keys` → remove old key |
| Change upload/export limits | `.env`: `PORR_EXPORT_MAX_ROWS_*`, `PORR_EXPORTS_PER_MINUTE` (restart workers) |
| Deploy a new version | Stop workers → update code → `pip install --require-hashes -r requirements.lock` → `migrate` (migration account) → `collectstatic` → start workers |
| Dependency security check | `pip-audit -r requirements.lock` (monthly and before each release) |
