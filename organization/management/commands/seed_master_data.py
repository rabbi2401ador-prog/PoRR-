from django.core.management.base import BaseCommand
from organization.models import Company, Department

MASTER = {
    "FPLC": ("IDLC Finance PLC", [
        ("ADMIN", "Administration (ADMIN)"),
        ("AM", "Archive Management (AM)"),
        ("BA", "Business Analytics (BA)"),
        ("CCIT", "Central Cheque Input Team (CCIT)"),
        ("CO", "Collection Operations (CO)"),
        ("CD", "Consumer Division (CD)"),
        ("CA", "Corporate Affairs (CA)"),
        ("CRD", "Corporate Division (CRD)"),
        ("CAD-CD", "Credit Administration - CD (CAD-CD)"),
        ("CAD-CORP", "Credit Administration - Corporate"),
        ("CAD-SCF", "Credit Administration - SCF (CAD-SCF)"),
        ("CAD-SME", "Credit Administration - SME (CAD-SME)"),
        ("CIB-CIF", "Credit Information Bureau & Customer Information File (CIB & CIF)"),
        ("CRM-CD", "Credit Risk Management - CD (CRM-CD)"),
        ("CRM-CENTRAL", "Credit Risk Management - Central (CRM-Central)"),
        ("CRM-SME", "Credit Risk Management - SME (CRM-SME)"),
        ("CED", "Customer Experience Department (CED)"),
        ("DO", "Deposit Operations (DO)"),
        ("ERM", "Enterprise Risk Management (ERM)"),
        ("FIN", "Finance (FIN)"),
        ("GBU", "Green Banking Unit (GBU)"),
        ("HR", "Human Resources (HR)"),
        ("IT", "Information Technology (IT)"),
        ("ICC", "Internal Control and Compliance (ICC)"),
        ("IFW", "Islamic Finance Wing (IFW)"),
        ("LV", "Legal Vetting (LV)"),
        ("LEGAL", "Legal"),
        ("MC-CSR", "Marketing Communications (MC) & CSR"),
        ("PBM-SME", "Products and Business Management - SME (PBM-SME)"),
        ("OS", "Operations Settlement (OS)"),
        ("SME", "Small & Medium Enterprise (SME)"),
        ("SAM", "Special Asset Management (SAM)"),
        ("RR", "Regulatory Reporting (RR)"),
        ("SPT", "Strategic Planning and Transformation (SP&T)"),
        ("SCF", "Supply Chain Finance (SCF)"),
        ("TAX", "Taxation (TAX)"),
        ("TECH-CRM-CD", "Technical (CRM-CD)"),
        ("TR", "Treasury (TR)"),
        ("WM", "Wealth Management (WM)"),
    ]),
    "SL": ("IDLC SL", [
        ("SL-TBD", "Trading & Business Development - IDLCSL"),
        ("SL-RES", "Research - IDLCSL"),
        ("SL-OPS", "Operations - IDLCSL"),
        ("SL-FA", "Finance & Administration - IDLCSL"),
        ("SL-ML", "Margin Loan - IDLCSL"),
        ("SL-CED", "CED - IDLCSL"),
    ]),
    "IL": ("IDLC IL", [
        ("IL-RA", "Risk and Analytics - IDLCIL"),
        ("IL-DPM", "Discretionary Portfolio Management - IDLCIL"),
        ("IL-IB", "Investment Banking - IDLCIL"),
        ("IL-ML", "Margin Loan - IDLCIL"),
        ("IL-FC", "Finance & Control - IDLCIL"),
        ("IL-OPS", "Operations - IDLCIL"),
        ("SFD-IDLCIL", "Structured Finance Department (SFD)-IDLCIL"),
    ]),
    "AML": ("IDLC AML", [
        ("AML-PM", "Portfolio Management - IDLCAML"),
        ("AML-MS", "Marketing & Sales - IDLCAML"),
        ("AML-OPS", "Operations - IDLCAML"),
        ("AML-FA", "Finance & Administration - IDLCAML"),
        ("AML-CED", "CED - IDLCAML"),
        ("AML-AIF", "Alternative Investment Funds - IDLCAML"),
        ("AML-RS", "Retail Sales - IDLCAML"),
    ]),
}

class Command(BaseCommand):
    help = "Create the four PoRR companies and their department master data."

    def handle(self, *args, **options):
        created_departments = 0
        for code, (name, departments) in MASTER.items():
            company, _ = Company.objects.update_or_create(
                code=code, defaults={"name": name, "is_active": True}
            )
            for dept_code, dept_name in departments:
                _, created = Department.objects.update_or_create(
                    company=company,
                    code=dept_code,
                    defaults={"name": dept_name, "is_active": True},
                )
                created_departments += int(created)
        self.stdout.write(self.style.SUCCESS(
            f"Master data loaded. Companies: {len(MASTER)}; departments configured: {sum(len(x[1]) for x in MASTER.values())}."
        ))
