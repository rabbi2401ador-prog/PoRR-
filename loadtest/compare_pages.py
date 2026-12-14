"""Capture a normalized fingerprint + query count of every page touched by the N+1 fix.
Run inside the LOAD-TEST COPY's manage.py shell. Env: LT_OUT (json path).
Comparing before/after JSON proves the optimisation changed no output.
"""
import hashlib, io, json, os, re
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from accounts.models import User
from organization.models import Company, Department

ST = "&status=VALID&status=EXPIRED&status=NA"
ALL = "report_type=overall&report_type=category&report_type=unit&report_type=details"
fplc = Company.objects.get(code="FPLC").id
fplc_depts = list(Department.objects.filter(company_id=fplc, is_active=True).order_by("id").values_list("id", flat=True)[:3])
dh = User.objects.get(cif_number="098765")
dh_depts = list(Department.objects.filter(division_id=dh.division_id, is_active=True).values_list("id", flat=True))
dep_q = "".join(f"&department={d}" for d in fplc_depts)
dh_q = "".join(f"&department={d}" for d in dh_depts[:2])

CASES = {
    "654321": [  # ADMIN
        "/dashboard/", f"/dashboard/?company={fplc}",
        f"/reports/?{ALL}{ST}&company={fplc}", f"/reports/?{ALL}{ST}&company={fplc}&format=xlsx",
        f"/reports/?{ALL}{ST}&company={fplc}{dep_q}", f"/reports/?{ALL}{ST}{dep_q}&format=xlsx",
        f"/reports/?{ALL}{ST}&company={fplc}&format=pdf",
        "/documents/unique/", "/documents/unique/?format=xlsx", f"/documents/unique/?company={fplc}",
    ],
    "098765": [  # DIVISION_HEAD
        "/dashboard/", f"/reports/?report_type=category&report_type=unit&report_type=details{ST}",
        f"/reports/?report_type=category&report_type=unit&report_type=details{ST}{dh_q}",
        f"/reports/?report_type=category&report_type=details{ST}&format=xlsx",
        "/documents/unique/", "/documents/unique/?format=xlsx",
    ],
    "119890": ["/dashboard/", "/documents/unique/", "/documents/unique/?format=xlsx"],  # HOD
    "894045": [f"/reports/?report_type=category&report_type=unit&report_type=details{ST}", "/dashboard/"],  # UORM
}

TIME = re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\s*(AM|PM|am|pm|a\.m\.|p\.m\.)?")
CSRF = re.compile(r'(name="csrfmiddlewaretoken" value=")[^"]+"')


def fingerprint(resp):
    ctype = resp.get("Content-Type", "")
    if "spreadsheetml" in ctype:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(resp.content))
        vals = [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
        text = "\n".join(TIME.sub("T", v) for v in vals if "Generated" not in v)
    elif "pdf" in ctype:
        import fitz
        with fitz.open(stream=resp.content, filetype="pdf") as d:
            text = TIME.sub("T", "\n".join(p.get_text() for p in d))
    else:
        text = TIME.sub("T", CSRF.sub(r'\1X"', resp.content.decode("utf-8", "replace")))
    return hashlib.sha256(text.encode()).hexdigest()[:16], len(text)


out = {}
for cif, urls in CASES.items():
    c = Client(HTTP_HOST="localhost")
    c.force_login(User.objects.get(cif_number=cif))
    for url in urls:
        connection.queries_log.clear()
        with CaptureQueriesContext(connection) as q:
            r = c.get(url)
        h, n = fingerprint(r)
        out[f"{cif} {url}"] = {"status": r.status_code, "hash": h, "chars": n, "queries": len(q.captured_queries)}
json.dump(out, open(os.environ["LT_OUT"], "w"), indent=1)
print(f"captured {len(out)} pages")
