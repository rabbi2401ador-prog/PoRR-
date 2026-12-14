from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required

from porr_project.permissions import admin_required
from django.http import JsonResponse
from django.core.exceptions import PermissionDenied
from django.shortcuts import render, redirect
from django.views.decorators.http import require_GET, require_POST
from organization.models import Department, Division, Company, OrganizationAuditEvent
from porr_project.input_validation import clean_id
from audit.models import AuditEvent
from audit.services import record
from .forms import CIFLoginForm, UserCreateForm, DivisionAssignmentForm

def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = CIFLoginForm(request.POST or None, request=request)
    if request.method == "POST" and form.is_valid():
        login(request, form.user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("dashboard")
    return render(request, "accounts/login.html", {"form": form})

@login_required
def logout_view(request):
    if request.method == "POST":
        logout(request)
        return redirect("login")
    return redirect("dashboard")

@login_required
@admin_required
def create_user_view(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        requested_role = form.cleaned_data["role"]
        if request.user.role == "ADMIN" and requested_role in ["ADMIN", "SUPER_ADMIN"]:
            form.add_error("role", "Only Super Admin can create Admin or Super Admin accounts.")
        else:
            created_user = form.save()
            record(request, AuditEvent.Action.USER_CREATE, created_user, changes={
                "role": {"before": None, "after": created_user.role},
                "company_id": {"before": None, "after": created_user.company_id},
                "department_id": {"before": None, "after": created_user.department_id},
            })
            if created_user.role == "DIVISION_HEAD" and created_user.division_id:
                OrganizationAuditEvent.objects.create(
                    actor=request.user, action="DIVISION_HEAD_ASSIGNMENT",
                    object_type="User", object_id=created_user.pk,
                    description=f"Assigned CIF {created_user.cif_number} to BORG/SORG '{created_user.division.name}'."
                )
            messages.success(request, "User account created successfully.")
            if created_user.role == "DIVISION_HEAD":
                return redirect("assign_division", pk=created_user.pk)
            return redirect("dashboard")
    return render(request, "accounts/create_user.html", {"form": form})

@login_required
@require_GET
def departments_for_company(request):
    company_id = clean_id(request.GET.get("company_id"))
    if not company_id:
        return JsonResponse({"departments": []})
    if request.user.role == "UORM":
        if str(request.user.company_id) != str(company_id):
            return JsonResponse({"departments": []}, status=403)
        departments = Department.objects.filter(company_id=request.user.company_id, is_active=True).order_by("name")
    elif request.user.role == "HOD":
        return JsonResponse({"departments": []}, status=403)
    elif request.user.role in ["ADMIN", "SUPER_ADMIN"]:
        departments = Department.objects.filter(company_id=company_id, is_active=True).order_by("name")
    else:
        return JsonResponse({"departments": []}, status=403)
    return JsonResponse({"departments": [{"id": d.id, "name": d.name} for d in departments]})


@login_required
@admin_required
def assign_division_view(request, pk):
    from django.shortcuts import get_object_or_404
    from .models import User
    target = get_object_or_404(User, pk=pk, role=User.Role.DIVISION_HEAD)
    form = DivisionAssignmentForm(
        request.POST or None,
        company=target.company,
        initial={"division": target.division_id},
    )
    if request.method == "POST" and form.is_valid():
        division = form.cleaned_data["division"]
        target.division = division
        target.company = division.company
        target.department = None
        previous_division_id = User.objects.filter(pk=target.pk).values_list("division_id", flat=True).first()
        target.save()
        record(request, AuditEvent.Action.DIVISION_ASSIGN, target,
               changes={"division_id": {"before": previous_division_id, "after": division.pk}},
               description=f"BORG/SORG '{division.name}'")
        OrganizationAuditEvent.objects.create(
            actor=request.user,
            action="DIVISION_HEAD_ASSIGNMENT",
            object_type="User",
            object_id=target.pk,
            description=f"Assigned CIF {target.cif_number} to BORG/SORG '{division.name}'.",
        )
        messages.success(request, f"BORG/SORG '{division.name}' assigned to {target.get_full_name() or target.cif_number}.")
        return redirect("user_list")
    return render(request, "accounts/assign_division.html", {"form": form, "target_user": target})


@login_required
@admin_required
def user_list_view(request):
    from organization.models import Company
    from .models import User
    role = request.GET.get("role", "UORM")
    company_id = clean_id(request.GET.get("company", ""))
    allowed_roles =["UORM", "HOD", "DIVISION_HEAD", "ADMIN"]
    if role not in allowed_roles:
        role = "UORM"
    users = User.objects.select_related("company", "department", "division").filter(role=role).order_by("first_name", "cif_number")
    if company_id:
        users = users.filter(company_id=company_id)
    return render(request, "accounts/user_list.html", {
        "users": users, "companies": Company.objects.filter(is_active=True).order_by("name"),
        "selected_role": role, "selected_company": company_id, "allowed_roles": allowed_roles,
        "role_choices": [(value, label) for value, label in User.Role.choices if value in allowed_roles],
    })


@login_required
@admin_required
@require_POST
def toggle_user_status(request, pk):
    from django.shortcuts import get_object_or_404
    from .models import User
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("user_list")
    if request.user.role != "SUPER_ADMIN" and target.role in ["ADMIN", "SUPER_ADMIN"]:
        raise PermissionDenied("Only Super Admin can change an Admin account status.")
    if (not target.is_active and target.role == "DIVISION_HEAD"
            and target.division_id and not target.division.is_active):
        # SEC-16: User.save() rejects an active Division Head on an inactive
        # division; explain instead of failing with a server error.
        messages.error(request, f"{target.get_full_name() or target.cif_number} cannot be activated: their "
                                f"BORG/SORG '{target.division.name}' is inactive. Reactivate it or assign another first.")
        return redirect("user_list")
    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    record(request, AuditEvent.Action.USER_ACTIVATE if target.is_active else AuditEvent.Action.USER_DEACTIVATE,
           target, changes={"is_active": {"before": not target.is_active, "after": target.is_active}})
    messages.success(request, f"{target.get_full_name() or target.cif_number} is now {'Active' if target.is_active else 'Inactive'}.")
    return redirect("user_list")


@login_required
def change_password_view(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        record(request, AuditEvent.Action.PASSWORD_CHANGE, user)
        messages.success(request, "Your password has been changed successfully.")
        return redirect("dashboard")
    return render(request, "accounts/change_password.html", {"form": form})


@login_required
@admin_required
def role_permission_settings_view(request):
    from .models import RolePermissionSettings
    settings_obj = RolePermissionSettings.current()
    if request.method == "POST":
        flags = ["team_erm_global_read", "team_erm_report_download", "borg_sorg_global_read", "borg_sorg_report_download"]
        before = {flag: getattr(settings_obj, flag) for flag in flags}
        settings_obj.team_erm_global_read = request.POST.get("team_erm_global_read") == "on"
        settings_obj.team_erm_report_download = request.POST.get("team_erm_report_download") == "on"
        settings_obj.borg_sorg_global_read = request.POST.get("borg_sorg_global_read") == "on"
        settings_obj.borg_sorg_report_download = request.POST.get("borg_sorg_report_download") == "on"
        settings_obj.updated_by = request.user
        settings_obj.save()
        changed = {flag: {"before": before[flag], "after": getattr(settings_obj, flag)}
                   for flag in flags if before[flag] != getattr(settings_obj, flag)}
        record(request, AuditEvent.Action.PERMISSIONS_CHANGE, settings_obj, changes=changed,
               description="" if changed else "Saved with no changes")
        messages.success(request, "Role permissions updated successfully.")
        return redirect("role_permission_settings")
    return render(request, "accounts/role_permission_settings.html", {"settings_obj": settings_obj})
