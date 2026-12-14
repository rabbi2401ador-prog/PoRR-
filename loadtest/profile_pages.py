"""Measure SQL query count, server time and response size per page and role (LOAD-TEST COPY only).
Run inside manage.py shell. Env: LT_PASSWORD, LT_LABEL.
"""
import os, time, json
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.db import connection
from accounts.models import User
from organization.models import Company

PW = os.environ["LT_PASSWORD"]
LABEL = os.environ.get("LT_LABEL", "")
fplc = Company.objects.get(code="FPLC").id
ALL_ST = "&status=VALID&status=EXPIRED&status=NA"
rep = "/reports/?report_type=category&report_type=unit&report_type=details" + ALL_ST

# A UORM with the most documents in their department
uorm = User.objects.filter(role="UORM", cif_number="894045").first()
pages = {
    "UORM": (uorm.cif_number, ["/dashboard/", "/documents/", rep + f"&department={uorm.department_id}", rep + f"&department={uorm.department_id}&format=xlsx"]),
    "HOD": ("119890", ["/dashboard/", "/documents/", "/documents/export/excel/", "/documents/export/pdf/", "/documents/unique/"]),
    "DIVISION_HEAD": ("098765", ["/dashboard/", "/documents/", "/reports/?report_type=category&report_type=unit&report_type=details" + ALL_ST]),
    "ADMIN": ("654321", ["/dashboard/", f"/dashboard/?company={fplc}", "/documents/", "/approvals/",
                         "/reports/?report_type=overall&report_type=category&report_type=details" + ALL_ST + f"&company={fplc}",
                         "/reports/?report_type=overall&report_type=category&report_type=details" + ALL_ST + f"&company={fplc}&format=xlsx",
                         "/reports/?report_type=overall&report_type=category&report_type=details" + ALL_ST + f"&company={fplc}&format=pdf",
                         "/documents/unique/?format=xlsx", "/users/"]),
}
rows = []
for role, (cif, urls) in pages.items():
    c = Client(HTTP_HOST="localhost")
    assert c.login(cif_number=cif, password=PW), f"login failed {cif}"
    for url in urls:
        with CaptureQueriesContext(connection) as q:
            t = time.perf_counter()
            r = c.get(url)
            ms = (time.perf_counter() - t) * 1000
        rows.append({"set": LABEL, "role": role, "url": url[:90], "status": r.status_code,
                     "queries": len(q.captured_queries), "ms": round(ms), "kb": round(len(r.content) / 1024)})
for x in rows:
    print(json.dumps(x))
