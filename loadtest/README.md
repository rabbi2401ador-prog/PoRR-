# PoRR load-test and performance kit

Tools used for the 2026-12-10 assessment ([SECURITY_PERFORMANCE_ASSESSMENT.md](../SECURITY_PERFORMANCE_ASSESSMENT.md)).
Re-run them after any change to dashboards, reports or registers, and before each release.

> **Always work on a COPY of the project and database.** `seed_copy_data.py` resets every
> user's password and adds thousands of synthetic documents. It refuses to run unless
> `LT_CONFIRM_COPY=yes` is set.

| File | Purpose |
|---|---|
| `seed_copy_data.py` | Give every account a known test password, add one test UORM per department, grow the copy to `LT_TARGET_DOCS` documents |
| `profile_pages.py` | SQL query count, server time and response size per page and role |
| `compare_pages.py` | Fingerprint 21 pages (HTML, Excel, PDF) — run before and after a refactor; identical hashes = identical output |
| `locustfile.py` | Mixed-role load scenario (70% UORM, 10% each Team ERM, BORG/SORG, PoRR Desk; 1–3 s think time) |
| `summarize.py` | Turns Locust CSV output into a per-step and per-endpoint table |

## 1. Make the copy

```powershell
robocopy D:\apps\porr D:\loadtest\porr /E /XD .venv .git logs .cache
cd D:\loadtest\porr
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock
.\.venv\Scripts\python.exe -m pip install waitress locust
```

Use a `.env` in the copy with `DJANGO_DEBUG=False`, a throw-away `DJANGO_SECRET_KEY`, a throw-away
`PORR_ATTACHMENT_ENCRYPTION_KEY` and `PORR_MFA_REQUIRED_ROLES=` (empty: the load test signs in with passwords only).

## 2. Seed and profile

```powershell
$env:LT_CONFIRM_COPY = "yes"; $env:LT_PASSWORD = "<test password>"; $env:LT_TARGET_DOCS = "5000"
.\.venv\Scripts\python.exe manage.py shell -c "exec(open(r'loadtest/seed_copy_data.py').read())"
$env:LT_LABEL = "5000docs"
.\.venv\Scripts\python.exe manage.py shell -c "exec(open(r'loadtest/profile_pages.py').read())"
```

## 3. Load test

```powershell
.\.venv\Scripts\waitress-serve.exe --threads=8 --listen=127.0.0.1:8100 porr_project.wsgi:application
# second window:
$env:LT_UORM_CIFS = "<comma-separated UORM CIFs from the copy>"
foreach ($u in 10,25,50,100) {
  .\.venv\Scripts\python.exe manage.py axes_reset
  locust -f loadtest\locustfile.py --host http://127.0.0.1:8100 --headless -u $u -r 10 -t 60s --only-summary --csv results\u$u
}
python loadtest\summarize.py results
```

## 4. Reference results (2026-12-10, 5,000 documents, one waitress process)

| Users | Before fixes: req/s · median · p95 | After Phases 1–2 |
|---|---|---|
| 10 | 2.6 · 1,100 ms · 6,400 ms | 5.0 · 68 ms · 680 ms |
| 25 | 2.8 · 5,600 ms · 16,000 ms | 11.1 · 240 ms · 1,400 ms |
| 50 | 2.5 · 8,600 ms · 34,000 ms | 12.3 · 2,200 ms · 3,800 ms |
| 100 | 3.0 · 21,000 ms · 30,000 ms | 13.6 · 5,900 ms · 7,600 ms |

A regression is worth investigating if median response at 25 users rises above ~500 ms on similar hardware.
