from django.contrib import messages
from django.contrib.auth.decorators import login_required

from porr_project.permissions import admin_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from audit.models import AuditEvent
from audit.services import record

from .forms import DivisionForm
from .models import Company, Department, Division, OrganizationAuditEvent


@login_required
@admin_required
def division_list(request):
    divisions = Division.objects.select_related("company").prefetch_related("departments").order_by("company__name", "name")
    return render(request, "organization/division_list.html", {"divisions": divisions})


@login_required
@admin_required
@transaction.atomic
def division_create(request):
    form = DivisionForm(request.POST or None, initial={"company": request.GET.get("company")} if request.GET.get("company") else None)
    if request.method == "POST" and form.is_valid():
        division = form.save()
        record(request, AuditEvent.Action.DIVISION_CREATE, division, changes={
            "company_id": {"before": None, "after": division.company_id},
            "name": {"before": None, "after": division.name},
            "departments": {"before": [], "after": sorted(division.departments.values_list("pk", flat=True))},
        })
        OrganizationAuditEvent.objects.create(
            actor=request.user, action="DIVISION_CREATE", object_type="Division",
            object_id=division.pk, description=f"Created BORG/SORG '{division.name}' under {division.company.name}."
        )
        messages.success(request, f"BORG/SORG '{division.name}' created successfully.")
        return redirect("division_list")
    return render(request, "organization/division_form.html", {"form": form, "page_title": "Add BORG/SORG"})


@login_required
@admin_required
@transaction.atomic
def division_edit(request, pk):
    division = get_object_or_404(Division, pk=pk)
    # Snapshot before binding the form (validation writes new values onto the instance).
    audit_before = {"company_id": division.company_id, "name": division.name,
                    "code": division.code, "is_active": division.is_active}
    form = DivisionForm(request.POST or None, instance=division)
    if request.method == "POST" and form.is_valid():
        old_department_ids = set(division.departments.values_list("pk", flat=True))
        form.save()
        new_department_ids = set(division.departments.values_list("pk", flat=True))
        added = sorted(new_department_ids - old_department_ids)
        removed = sorted(old_department_ids - new_department_ids)
        audit_after = {"company_id": division.company_id, "name": division.name,
                       "code": division.code, "is_active": division.is_active}
        changes = {k: {"before": audit_before[k], "after": v} for k, v in audit_after.items() if audit_before[k] != v}
        if added or removed:
            changes["departments"] = {"before": sorted(old_department_ids), "after": sorted(new_department_ids)}
        disabled_heads = []
        if audit_before["is_active"] and not division.is_active:
            # SEC-16: deactivating through Edit must have the same effect as the
            # Activate/Deactivate button - its BORG/SORG accounts lose access.
            disabled_heads = list(division.head_users.filter(is_active=True).values_list("cif_number", flat=True))
            division.head_users.update(is_active=False)
            messages.warning(request, "BORG/SORG deactivated. Assigned BORG/SORG accounts have been disabled.")
        record(request, AuditEvent.Action.DIVISION_UPDATE, division, changes=changes,
               description=(f"Disabled BORG/SORG accounts: {', '.join(disabled_heads)}" if disabled_heads else ""))
        OrganizationAuditEvent.objects.create(
            actor=request.user, action="DIVISION_MAPPING_UPDATE", object_type="Division",
            object_id=division.pk,
            description=f"Updated current Department mapping for BORG/SORG '{division.name}'. Added Department IDs: {added}; removed Department IDs: {removed}."
        )
        messages.success(request, "BORG/SORG and current Department mapping updated.")
        return redirect("division_list")
    return render(request, "organization/division_form.html", {"form": form, "page_title": "Edit BORG/SORG", "division": division})


@login_required
@admin_required
@require_POST
def division_toggle_status(request, pk):
    division = get_object_or_404(Division, pk=pk)
    division.is_active = not division.is_active
    division.save(update_fields=["is_active", "updated_at"])
    OrganizationAuditEvent.objects.create(
        actor=request.user, action="DIVISION_STATUS_CHANGE", object_type="Division",
        object_id=division.pk, description=f"BORG/SORG '{division.name}' status changed to {'Active' if division.is_active else 'Inactive'}."
    )
    disabled_heads = []
    if not division.is_active:
        disabled_heads = list(division.head_users.filter(is_active=True).values_list("cif_number", flat=True))
        division.head_users.update(is_active=False)
    record(request, AuditEvent.Action.DIVISION_STATUS, division,
           changes={"is_active": {"before": not division.is_active, "after": division.is_active}},
           description=(f"Disabled BORG/SORG accounts: {', '.join(disabled_heads)}" if disabled_heads else ""))
    if not division.is_active:
        messages.warning(request, "BORG/SORG deactivated. Assigned BORG/SORG accounts have been disabled.")
    else:
        messages.success(request, "BORG/SORG reactivated. Re-enable assigned BORG/SORG accounts if appropriate.")
    return redirect("division_list")
