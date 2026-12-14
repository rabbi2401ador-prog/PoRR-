from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from organization.models import Company, Department
from accounts.models import User
from documents.models import DocumentDepartment


class Command(BaseCommand):
    help = (
        "Move the mistakenly assigned Structured Finance Department from IDLC FPLC "
        "to IDLC IL, consolidating it with the existing IDLC IL SFD department."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            fplc = Company.objects.get(code="FPLC")
            il = Company.objects.get(code="IL")
        except Company.DoesNotExist as exc:
            raise CommandError("Both IDLC FPLC and IDLC IL companies must exist.") from exc

        wrong = Department.objects.filter(
            company=fplc, code="SFD-IDLCIL"
        ).first()
        correct = Department.objects.filter(
            company=il, code__in=["IL-SFD", "SFD-IDLCIL"]
        ).first()

        if wrong is None and correct is None:
            self.stdout.write(self.style.WARNING(
                "No SFD department record found. Nothing to update."
            ))
            return

        target_name = "Structured Finance Department (SFD)-IDLCIL"
        target_code = "SFD-IDLCIL"

        if correct is None:
            # No IDLC IL copy exists: move the original row to IDLC IL.
            if wrong.division_id and wrong.division.company_id != il.id:
                raise CommandError(
                    "The FPLC SFD department is assigned to a Division outside IDLC IL. "
                    "Reassign its Division before moving this department."
                )
            wrong.company = il
            wrong.code = target_code
            wrong.name = target_name
            wrong.save()
            self.stdout.write(self.style.SUCCESS(
                "Moved SFD department from IDLC FPLC to IDLC IL."
            ))
            return

        # An IDLC IL SFD department already exists. Consolidate only if the
        # mistakenly tagged FPLC record has no linked users/documents.
        if wrong:
            linked_documents = DocumentDepartment.objects.filter(department=wrong).count()
            linked_users = User.objects.filter(department=wrong).count()
            if linked_documents or linked_users:
                raise CommandError(
                    f"The FPLC SFD row has {linked_documents} document link(s) and "
                    f"{linked_users} user(s). No changes were made. Review these "
                    "assignments before merging to avoid changing document ownership."
                )
            if wrong.division_id and not correct.division_id:
                if wrong.division.company_id != il.id:
                    raise CommandError(
                        "The FPLC SFD row is mapped to a Division outside IDLC IL. "
                        "No changes were made."
                    )
                correct.division = wrong.division
                correct.save(update_fields=["division"])
            wrong.delete()

        correct.code = target_code
        correct.name = target_name
        correct.is_active = True
        correct.save(update_fields=["code", "name", "is_active"])

        self.stdout.write(self.style.SUCCESS(
            "SFD department is now registered once under IDLC IL as "
            "'Structured Finance Department (SFD)-IDLCIL'. The mistaken IDLC FPLC "
            "entry was removed."
        ))
