"""Seed a COPY of PoRR with known passwords and synthetic documents for load testing.

DANGER: this RESETS EVERY USER'S PASSWORD in the database it runs against.
It refuses to run unless LT_CONFIRM_COPY=yes is set. Never run it on a real database.

Run (from the copy's folder):
  set LT_CONFIRM_COPY=yes& set LT_TARGET_DOCS=5000& set LT_PASSWORD=<test password>
  .venv\\Scripts\\python.exe manage.py shell -c "exec(open(r'loadtest/seed_copy_data.py').read())"
"""
import os
if os.environ.get("LT_CONFIRM_COPY") != "yes":
    raise SystemExit("Refusing to run: this resets every password. Set LT_CONFIRM_COPY=yes only on a COPY of the database.")
if not os.environ.get("LT_PASSWORD"):
    raise SystemExit("Set LT_PASSWORD to the test password to give every account in the copy.")
import os, random
from datetime import date, timedelta
from django.db import transaction
from django.utils import timezone
from accounts.models import User
from organization.models import Company, Department
from documents.models import Document, DocumentDepartment

PW = os.environ["LT_PASSWORD"]
TARGET = int(os.environ.get("LT_TARGET_DOCS", "0"))
rnd = random.Random(42)

# 1. Known passwords on every existing user (copy DB only).
for u in User.objects.all():
    u.set_password(PW)
    u.save(update_fields=["password"])

# 2. One synthetic UORM per active department (for realistic per-dept load).
created_users = 0
for d in Department.objects.filter(is_active=True).select_related("company"):
    cif = f"LT{d.id:05d}"
    if not User.objects.filter(cif_number=cif).exists():
        u = User(cif_number=cif, email=f"lt{d.id}@example.invalid", first_name="LT", last_name=d.code,
                 role=User.Role.UORM, company=d.company, department=d)
        u.set_password(PW)
        u.save()
        created_users += 1

# 3. Synthetic documents up to TARGET.
have = Document.objects.count()
need = max(0, TARGET - have)
admin = User.objects.filter(role="SUPER_ADMIN").first()
companies = list(Company.objects.filter(is_active=True))
depts = {c.id: list(Department.objects.filter(company=c, is_active=True)) for c in companies}
types = [t for t, _ in Document.DocumentType.choices]
today = date.today()
batch = 500
made = 0
while made < need:
    n = min(batch, need - made)
    with transaction.atomic():
        docs = []
        for i in range(n):
            c = rnd.choice(companies)
            common = rnd.random() < 0.25 and len(depts[c.id]) >= 2
            st = rnd.choices(["APPROVED", "PENDING", "REJECTED"], [0.85, 0.1, 0.05])[0]
            mode = rnd.choices(["MANUAL", "TWO_YEARS", "NA"], [0.6, 0.3, 0.1])[0]
            appr = today - timedelta(days=rnd.randint(0, 1200))
            val = None if mode == "NA" else (appr + timedelta(days=730) if mode == "TWO_YEARS" else today + timedelta(days=rnd.randint(-400, 700)))
            docs.append(Document(
                company=c, document_type=rnd.choice(types), name=f"LT Policy {have + made + i:06d}",
                criteria="COMMON" if common else "ONE_OFF", version_number=f"v{rnd.randint(1,9)}.0",
                policy_owner="LT Owner", final_approval_authority="Board", approval_date=appr,
                validity_mode=mode, validity_date=val, workflow_status=st, submitted_by=admin,
                reviewed_by=admin if st != "PENDING" else None,
                reviewed_at=timezone.now() if st != "PENDING" else None,
            ))
        Document.objects.bulk_create(docs)
        links = []
        for d in docs:
            pool = depts[d.company_id]
            k = rnd.randint(2, min(4, len(pool))) if d.criteria == "COMMON" else 1
            for dep in rnd.sample(pool, k):
                links.append(DocumentDepartment(document=d, department=dep))
        DocumentDepartment.objects.bulk_create(links)
    made += n

print(f"passwords reset; synthetic users +{created_users}; documents {have} -> {Document.objects.count()}; "
      f"assignments {DocumentDepartment.objects.count()}; users {User.objects.count()}")
