# IDLC PoRR — Project Memory

> Running log of **where the project is now** and **what we found or will build next**.
> Update this file at the end of every working session: move finished items from *Next* to
> *Now*, add new findings, and add a line to the session log at the bottom.

**Last updated:** 2026-12-10 · **Version:** v1.1.4 · **Environment:** local development (Windows 11)

**Deployment guide for R (PDF):** [docs/deployment/PoRR_Deployment_Guide.pdf](docs/deployment/PoRR_Deployment_Guide.pdf) — handover ZIP: `python deploy/build_handover_package.py` → `dist/`

**Status report (PDF, updated after every change):** [docs/status/PoRR_Status_Report.pdf](docs/status/PoRR_Status_Report.pdf) — edit `docs/status/status_data.py`, rebuild with `python docs/status/build_status_pdf.py`

**See also:** [DOCUMENTATION.md](DOCUMENTATION.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY_PERFORMANCE_ASSESSMENT.md](SECURITY_PERFORMANCE_ASSESSMENT.md) ·
`DEV_CREDENTIALS.md` (local accounts, git-ignored)

---

## 1. Status at a glance

| Area | Now | Next |
|---|---|---|
| **Environment** | Unzipped to `d:\project\Rabbi_Project\IDLC_PoRR_V.1.-Master`. New Python 3.12 venv (`.venv`, built with `uv`). Old `.venv` from the ZIP renamed to `.venv.from-zip` (unusable, from another PC) | Delete `.venv.from-zip`. Decide whether to run the server as a Windows service for longer use |
| **Server** | Django dev server at http://127.0.0.1:8000/ (`manage.py runserver`). Login page and static files verified (HTTP 200) | Production-style hosting (waitress + IIS) when moving beyond local testing |
| **Database** | SQLite `db.sqlite3` as shipped: 4 companies, 59 departments, 2 divisions, 6 users, 10 documents (8 approved, 1 pending, 1 rejected), 10 PDFs, 6 audit events. All migrations applied. Original copy saved in the session scratchpad | Plan the MySQL switch (`DB_ENGINE=mysql`) and a data migration |
| **Credentials** | 6 CIF accounts recorded in `DEV_CREDENTIALS.md` (one per role). Passwords not known — only hashes in the DB | Fill in passwords when the owner shares them, or reset with `changepassword` (owner's decision) |
| **Configuration** | `.env`: DEBUG on, SQLite, localhost hosts. No attachment encryption key. No SMTP | Generate an encryption key before enabling encryption; production `.env` values |
| **Tests** | **141 tests, all passing** (CI workflow in `.github/workflows/ci.yml`) — all four failures are tests that were not updated after design changes (see §3) | Update the 4 tests; add tests for approvals, downloads, user management, exports, notification command |
| **Documentation** | `DOCUMENTATION.md`, `ARCHITECTURE.md`, `MEMORY.md`, `DEV_CREDENTIALS.md` created. `.gitignore` updated to exclude `DEV_CREDENTIALS.md` | Keep in step with code changes; translate the `*_BN.txt` release notes into the docs on each release |
| **Git** | Repo has one commit (`first commit`). New docs not committed yet | Commit the docs and test fixes on a branch when asked |

---

## 2. Features — built vs. planned

| Module | Built (now) | Next / to develop |
|---|---|---|
| Authentication | CIF-number login, logout, change password | Password reset by company email, MFA/SSO, session timeout, login audit |
| Roles | UORM, Team ERM (HOD), BORG/SORG (DIVISION_HEAD), PoRR Desk (ADMIN), Super Admin; 4 permission switches | Separate Super Admin-only switches; audit permission changes |
| Organisation | 4 companies, 59 departments, divisions with department checklist mapping, audit events for division actions | Confirm SFD-IDLCIL placement with the owner; audit user changes too |
| Document register | Role-scoped register, one row per department, Team ERM Excel/PDF export | Fix BORG/SORG seeing pending/rejected; NOT_SET status filter |
| Submission & approval | One-off / Common, PDF upload (2 files, 25 MB), approve / reject with reason, resubmit, admin auto-approve | Status guards on approve/reject; attachment removal; soft-delete UI; document version history |
| Discontinue | Discontinue / reinstate with who and when | Block editing and approval of discontinued documents |
| Attachments | Protected download; Fernet encryption via manual command | Encrypt on upload automatically; stream large files instead of reading them into memory |
| Dashboards | Separate dashboards for each role | Make counting consistent with reports; fix N+1 queries |
| Reports | Overall / Category / Unit / Details; Excel, PDF, PNG; aging column; Unique Document List | Share one validity function; query optimisation |
| Notifications | In-app, exactly 30 days before expiry, daily command | Window-based matching (≤ 30 days, not yet notified), 7-day and expired reminders, email delivery, Task Scheduler entry |
| Deployment | Local only | Production checklist in DOCUMENTATION.md §15 |

---

## 3. Findings log

Findings from the code analysis on 2026-12-10. Severity: **H** high · **M** medium · **L** low.

| # | Sev | Finding (now) | Proposed next step | State |
|---|:-:|---|---|---|
| F1 | H | BORG/SORG register is not filtered to `APPROVED` → division heads see others' pending/rejected documents (`documents/views.py:89-98`) | Filter the BORG/SORG register to approved documents only; add a test | ✅ Fixed 2026-12-10 |
| F2 | H | `document_approve` / `document_reject` do not check the current status or discontinued flag (`documents/views.py:682-713`) | Allow only `PENDING` → approve/reject; refuse discontinued | ✅ Fixed 2026-12-10 |
| F3 | M | Dashboards count all workflow states per assignment; reports count approved only; UORM dashboard counts unique documents → totals differ between screens | Agree one counting rule with the owner, then apply it everywhere | Open — needs owner decision |
| F4 | M | Expiry job matches exactly `today + 30`; a missed day means no alert; in-app only | Match `validity_date <= today+30` and not yet notified; add email | ✅ Fixed 2026-12-10 (Phase 3) |
| F5 | M | New uploads stored unencrypted; encryption is a manual command | Encrypt on upload when a key is configured | ✅ Fixed 2026-12-10 |
| F6 | M | N+1 queries across `dashboard/views.py` and `dashboard/reporting.py` | Use aggregate/annotate queries and prefetch | ✅ Fixed 2026-12-10 |
| F7 | M | No audit for user creation, enable/disable, permission changes, approvals, logins | Generic audit model or extend `OrganizationAuditEvent` | ✅ Fixed 2026-12-10 |
| F8 | M | `DEBUG`/`SECRET_KEY` fall back to dev defaults if `.env` is missing; HTTPS/HSTS/secure cookies, logging, session timeout not set | Production settings module or fail-closed defaults | ✅ Fixed 2026-12-10 |
| F9 | L | Document create is not atomic; attachment save logic duplicated in form and views | Wrap in `transaction.atomic`; one save path | ✅ Fixed 2026-12-10 (Phase 3) |
| F10 | L | No way to delete an attachment → 2-file limit can block replacement | Add remove-attachment action | ✅ Fixed 2026-12-10 (Phase 3) |
| F11 | L | Re-enabling a BORG/SORG user with an inactive division raises an unhandled `ValueError` (HTTP 500) | Catch and show a message | ✅ Fixed 2026-12-10 |
| F12 | L | `user_passes_test` sends unauthorised users to the login page instead of 403 | Raise `PermissionDenied` | ✅ Fixed 2026-12-10 |
| F13 | L | Mixed `date.today()` / `timezone.localdate()` | Use `timezone.localdate()` everywhere | ✅ Fixed 2026-12-10 |
| F14 | L | Dead code: duplicate `display_name` properties, unused `documents/context_processors.py`, unused dashboard helpers, `{% if True %}` in `base.html`, unreachable HOD branches in reports | Clean up | ✅ Fixed 2026-12-10 |
| F15 | L | Role label change has no migration (`0005_alter_user_role` pending) | Run `makemigrations accounts` when committing | ✅ Fixed 2026-12-10 |
| F16 | L | 4 out-of-date tests (`documents` ×1, `dashboard` ×3) | Update tests to the current design | ✅ Fixed 2026-12-10 |
| F17 | L | "On-Off Document" typo for One-off | Rename label | ✅ Fixed 2026-12-10 |
| F18 | Info | README says 60 departments; seed and DB have 59 | Confirm the correct list with the owner | Open — needs owner input |

---

## 4. Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-10 | Use the shipped `db.sqlite3` as the development database | It already contains realistic test data for every role |
| 2026-12-10 | Do not generate the pending `0005_alter_user_role` migration yet | It only changes display labels; avoid modifying the delivered code without the owner |
| 2026-12-10 | Do not change any application code during setup | The owner will decide the next tasks |
| 2026-12-10 | Keep `DEV_CREDENTIALS.md` out of Git | It holds account information |
| 2026-12-10 | PoRR Desk edits to an **approved** document send it back to Pending for re-approval | Register must never show unreviewed content as approved (SEC-04). Reversible if the owner prefers in-place admin corrections |
| 2026-12-10 | Admin-created documents stay auto-approved; self-approval is **not** blocked | Changing segregation of duties is a business decision — listed in open questions |
| 2026-12-10 | Lockout = 5 failures per CIF + IP for 15 minutes (`AXES_FAILURE_LIMIT`, `AXES_COOLOFF_MINUTES` in `.env` override) | Common default; combining CIF + IP stops an attacker locking out a real user from another PC |
| 2026-12-10 | Pagination at 100 rows; exports unpaginated | Keeps pages fast while exports stay complete |

---

## 5. Open questions for the project owner

1. What are the passwords for the six development accounts, or may they be reset?
2. Which counting rule should dashboards and reports share (F3)?
3. Should BORG/SORG ever see pending or rejected documents (F1)?
4. Should *Structured Finance Department (SFD)-IDLCIL* sit under FPLC or IDLC IL, and is 59 or 60 the right department count (F18)?
5. Target hosting: IIS + waitress on Windows Server with MySQL — confirmed?
6. Is email delivery (notifications, password reset) in scope for the next phase?
7. Should admin-created documents also go through a second approver (segregation of duties), and should approvers be blocked from approving their own submissions?
8. Is re-approval after editing an approved document the desired behaviour (decision above)?
9. Who in IDLC IT provides the TLS certificate, SMTP relay and (later) SSO identity provider?

---

## 6. Session log

| Date | Work done |
|---|---|
| 2026-12-10 | Unzipped `IDLC_PoRR_V.1.-Master-07.zip`; built Python 3.12 venv; installed requirements; verified `check`, migrations and data; ran tests (27/31); started dev server on :8000. Recorded dev accounts in `DEV_CREDENTIALS.md`. Analysed all four apps and wrote `DOCUMENTATION.md`, `ARCHITECTURE.md` and this file |
| 2026-12-10 | **PDF reading fix (owner request):** file names on Review/Edit open `/attachments/<id>/view/` in a new tab (inline, browser PDF reader with download/print); Download link kept; same permissions; audited as ATTACHMENT_VIEW; no-store caching; PDFs served without the HTML CSP (would block the reader). Verified in Chrome with a real PDF. 141/141 tests. Status PDF rev 1.2 |
| 2026-12-10 | Fixed an intermittent test failure: two-factor tests depended on timing (1-s throttle, 30-s code window) and tests shared the app's file cache. Tests now use a long throttle, re-send the exact used code, and get an in-memory cache from `porr_project/test_runner.py`. 135/135, stable across 3 back-to-back runs |
| 2026-12-10 | **Phase 3 complete:** atomic document saves + attachment removal; expiry notifications (30/7/expired windows, email when SMTP set); CSP (assets self-hosted, inline JS moved to `static/js`, strict headers; browser-tested); **MFA (django-otp TOTP) for PoRR Desk/Super Admin — dev admins 654321/109890 must enrol at next sign-in; `PORR_MFA_REQUIRED_ROLES=` in `.env` turns it off for dev**; per-request permission memo + indexes; CI workflow; `loadtest/` kit. 134/134 tests; attack re-run all protected; load unchanged (11.2 req/s @25 users) |
| 2026-12-10 | **Phase 2 complete (9 items):** audit app (append-only + DB triggers, Audit Log page); PDF encryption on upload (MultiFernet, rotate command; dev key added to `.env` — owner must back it up; 10 existing PDFs still plaintext, owner to run `encrypt_existing_attachments`); upload 413/2-file cap + PDF active-content scan; 30-min idle sessions, `DJANGO_HTTPS` switch, logging to `logs/`; export caps + rate limit; SQL dashboard aggregation; `admin_required` 403; forced first-login password change; `requirements.lock` with hashes; `deploy/` kit (waitress, Task Scheduler, IIS, MySQL); 4 stale tests updated → **112/112 pass**. Load test at 5,000 docs: 3.0 → 13.6 req/s, median 1.1 s → 68 ms at 10 users |
| 2026-12-10 | **Phase 1 fixes applied (9 items):** login lockout (django-axes 9.1, 5 tries/15 min); approval guards + optimistic lock + re-approval after editing approved docs; UORM Common docs must include own dept; BORG/SORG approved-only (register + dashboard); discontinued PDFs hidden from UORM + download role allow-list; `porr_project/input_validation.py` for all URL IDs/dates; `porr_project/excel_safety.py` on all 3 Excel exports; N+1 removed (−92% queries, identical output on 21 pages); pagination (`porr_project/pagination.py`, `templates/includes/pagination.html`, 100 rows). 25 new tests (69 total, same 4 stale failures). Live attack re-run: all Phase 1 items protected. Dev server now runs with auto-reload |
| 2026-12-10 | **Phase 0 security fixes applied:** `.gitignore` now excludes `storage/`, `.venv*/`, all `*.sqlite3`, `.env.*`, backups; `settings.py` — DEBUG defaults to False, SECRET_KEY required (no fallback) and must be strong when DEBUG is off; new random SECRET_KEY in `.env`; 5 shipped login sessions deleted. Backups in `d:\project\Rabbi_Project\backups\`. Tests unchanged (27/31). Password rotation for the 6 accounts is the **owner's own task** — do not do it (owner instruction 2026-12-10) |
| 2026-12-10 | Security, performance and load assessment → `SECURITY_PERFORMANCE_ASSESSMENT.md`: 0 critical, 4 high, 9 medium, 11 low/info; 7 findings exploited live on an isolated copy. Capacity with current code: ~6 req/s at 1,000 docs, ~3 req/s at 5,000 docs (≈10 active users). Pip-audit clean. Next: Phase 0 items (rotate passwords, clear sessions, new SECRET_KEY, DEBUG default off, git-ignore storage/) |
