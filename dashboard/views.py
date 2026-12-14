from datetime import date
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import render, get_object_or_404
from organization.models import Company, Department, Division
from documents.models import Document, DocumentDepartment
from porr_project.input_validation import clean_id


def _approved_documents():
    return Document.objects.filter(
        workflow_status=Document.WorkflowStatus.APPROVED,
        is_deleted=False,
        is_discontinued=False,
    ).prefetch_related("departments")


def _register_documents():
    """Use the same base scope as Document Register for admin-facing summaries."""
    return Document.objects.filter(
        is_deleted=False,
        is_discontinued=False,
    ).prefetch_related("departments")


_STATUS_KEYS = ("total", "valid", "expired", "not_set", "na")


def _validity_bucket_filters(prefix=""):
    """
    SQL filters that reproduce Document.validity_status for each bucket
    (only APPROVED documents fall into a bucket; others count in total only).
    ``prefix`` is the path to the Document from the queried model, e.g. "document__".
    """
    today = timezone.localdate()
    approved = Q(**{f"{prefix}workflow_status": Document.WorkflowStatus.APPROVED})
    na = Q(**{f"{prefix}validity_mode": Document.ValidityMode.NA})
    return {
        "valid": approved & ~na & Q(**{f"{prefix}validity_date__gte": today}),
        "expired": approved & ~na & Q(**{f"{prefix}validity_date__lt": today}),
        "not_set": approved & ~na & Q(**{f"{prefix}validity_date__isnull": True}),
        "na": approved & na,
    }


def _status_counts(queryset):
    """Unique-document counts in ONE query (was 5 queries per call)."""
    today = timezone.localdate()
    na = Q(validity_mode=Document.ValidityMode.NA)
    return queryset.order_by().aggregate(
        total=Count("pk", distinct=True),
        valid=Count("pk", distinct=True, filter=Q(validity_date__gte=today)),
        expired=Count("pk", distinct=True, filter=Q(validity_date__lt=today)),
        not_set=Count("pk", distinct=True, filter=Q(validity_date__isnull=True) & ~na),
        na=Count("pk", distinct=True, filter=na),
    )


def _assignment_status_counts(queryset, department_ids=None):
    """
    Count the same rows shown in Document Register: one row per
    document-to-department assignment, rather than one row per unique document.
    Documents without a department assignment are counted once, matching the
    register's fallback row for unassigned documents.

    A queryset is counted in SQL (2 queries, independent of document count);
    an already-loaded list (departments prefetched) is counted in Python.
    """
    if isinstance(queryset, list):
        return _assignment_status_counts_in_python(queryset, department_ids)
    assignments = DocumentDepartment.objects.filter(document__in=queryset)
    if department_ids is not None:
        assignments = assignments.filter(department_id__in=department_ids)
    assigned = assignments.order_by().aggregate(
        total=Count("pk"),
        **{key: Count("pk", filter=condition) for key, condition in _validity_bucket_filters("document__").items()},
    )
    unassigned = queryset.order_by().filter(departments__isnull=True).aggregate(
        total=Count("pk", distinct=True),
        **{key: Count("pk", distinct=True, filter=condition) for key, condition in _validity_bucket_filters().items()},
    )
    return {key: (assigned[key] or 0) + (unassigned[key] or 0) for key in _STATUS_KEYS}


def _assignment_status_counts_in_python(documents, department_ids=None):
    counts = {"total": 0, "valid": 0, "expired": 0, "not_set": 0, "na": 0}
    wanted = set(department_ids) if department_ids is not None else None
    for document in documents:
        # Filter the prefetched departments in Python: calling .filter() here
        # would issue one SQL query per document (N+1).
        all_departments = document.departments.all()
        if wanted is not None:
            assignment_count = sum(1 for department in all_departments if department.pk in wanted)
        else:
            assignment_count = len(all_departments)
        # Keep a fallback row only for genuinely unassigned documents.
        if assignment_count == 0 and not all_departments:
            assignment_count = 1
        counts["total"] += assignment_count
        status = document.validity_status
        if status == "VALID":
            counts["valid"] += assignment_count
        elif status == "EXPIRED":
            counts["expired"] += assignment_count
        elif status == "NA":
            counts["na"] += assignment_count
        elif status == "NOT_SET":
            counts["not_set"] += assignment_count
    return counts


def _category_rows(grouped):
    rows = []
    for key, label in Document.DocumentType.choices:
        counts = {name: grouped.get(key, {}).get(name, 0) or 0 for name in _STATUS_KEYS}
        total_classified = counts["valid"] + counts["expired"]
        rows.append({
            "key": key, "label": label, **counts,
            "valid_width": round(counts["valid"] * 100 / total_classified, 1) if total_classified else 0,
            "expired_width": round(counts["expired"] * 100 / total_classified, 1) if total_classified else 0,
        })
    return rows


def _category_summary(queryset):
    """Unique-document counts per document type in ONE grouped query (was 5 x 7)."""
    today = timezone.localdate()
    na = Q(validity_mode=Document.ValidityMode.NA)
    grouped = {
        row["document_type"]: row
        for row in queryset.order_by().values("document_type").annotate(
            total=Count("pk", distinct=True),
            valid=Count("pk", distinct=True, filter=Q(validity_date__gte=today)),
            expired=Count("pk", distinct=True, filter=Q(validity_date__lt=today)),
            not_set=Count("pk", distinct=True, filter=Q(validity_date__isnull=True) & ~na),
            na=Count("pk", distinct=True, filter=na),
        )
    }
    return _category_rows(grouped)


def _assignment_category_summary(queryset):
    """Category totals on the same document-to-department row basis as the register
    (every assigned department counts; unassigned documents count once) - in SQL."""
    grouped = {}
    assigned = DocumentDepartment.objects.filter(document__in=queryset).order_by().values(
        "document__document_type"
    ).annotate(
        total=Count("pk"),
        **{key: Count("pk", filter=condition) for key, condition in _validity_bucket_filters("document__").items()},
    )
    for row in assigned:
        grouped[row["document__document_type"]] = {name: row[name] for name in _STATUS_KEYS}
    unassigned = queryset.order_by().filter(departments__isnull=True).values("document_type").annotate(
        total=Count("pk", distinct=True),
        **{key: Count("pk", distinct=True, filter=condition) for key, condition in _validity_bucket_filters().items()},
    )
    for row in unassigned:
        bucket = grouped.setdefault(row["document_type"], {name: 0 for name in _STATUS_KEYS})
        for name in _STATUS_KEYS:
            bucket[name] += row[name]
    return _category_rows(grouped)


def _department_summary(company):
    """Per-department unique-document counts for one company in ONE grouped query
    (was 5 queries per department)."""
    today = timezone.localdate()
    na = Q(document__validity_mode=Document.ValidityMode.NA)
    stats = {
        row["department_id"]: row
        for row in DocumentDepartment.objects.filter(
            department__company=company, department__is_active=True,
            document__is_deleted=False, document__is_discontinued=False,
        ).order_by().values("department_id").annotate(
            total=Count("document", distinct=True),
            valid=Count("document", distinct=True, filter=Q(document__validity_date__gte=today)),
            expired=Count("document", distinct=True, filter=Q(document__validity_date__lt=today)),
            not_set=Count("document", distinct=True, filter=Q(document__validity_date__isnull=True) & ~na),
            na=Count("document", distinct=True, filter=na),
        )
    }
    result = []
    for department in Department.objects.filter(company=company, is_active=True).order_by("name"):
        counts = {name: stats.get(department.pk, {}).get(name, 0) for name in _STATUS_KEYS}
        counts["valid_pct"] = round(counts["valid"] * 100 / counts["total"], 1) if counts["total"] else 0
        counts["expired_pct"] = round(counts["expired"] * 100 / counts["total"], 1) if counts["total"] else 0
        result.append({"department": department, **counts})
    return result


@login_required
def dashboard(request):
    user = request.user
    today = timezone.localdate()
    approved = _approved_documents()

    if user.role == "DIVISION_HEAD":
        if not user.division_id or not user.division.is_active:
            return render(request, "dashboard/division_assignment_pending.html", {
                "message": "Your account has not been assigned to an active BORG/SORG. Please contact the PoRR Administrator."
            }, status=200)
        division = get_object_or_404(
            Division.objects.select_related("company"),
            pk=user.division_id,
            is_active=True,
        )

        # Use exactly the same visibility scope and department assignments as
        # Document Register. That page displays one row per assigned department
        # (or one fallback row for an unassigned document) and, for BORG/SORG,
        # only APPROVED documents. Dashboard totals count those same rows.
        from documents.views import visible_documents
        docs = visible_documents(user).filter(
            workflow_status=Document.WorkflowStatus.APPROVED
        ).distinct().prefetch_related("departments")
        mapped_department_ids = list(Department.objects.filter(
            company=division.company,
            division=division,
            is_active=True,
        ).values_list("id", flat=True))
        # Load the documents once (departments prefetched) and do all per-unit
        # grouping in Python. The previous version ran one query per mapped
        # department plus one per document (1,700+ queries at 5,000 documents).
        docs_list = list(docs)
        mapped_department_set = set(mapped_department_ids)
        counts = _assignment_status_counts(docs_list, department_ids=mapped_department_ids)
        classified = counts["valid"] + counts["expired"]
        counts["valid_pct"] = round(counts["valid"] * 100 / classified, 1) if classified else 0
        counts["expired_pct"] = round(counts["expired"] * 100 / classified, 1) if classified else 0

        per_department = {}
        for document in docs_list:
            status = document.validity_status
            for department in document.departments.all():
                if department.pk not in mapped_department_set:
                    continue
                bucket = per_department.setdefault(
                    department.pk, {"total": 0, "valid": 0, "expired": 0, "not_set": 0, "na": 0}
                )
                bucket["total"] += 1
                if status == "VALID":
                    bucket["valid"] += 1
                elif status == "EXPIRED":
                    bucket["expired"] += 1
                elif status == "NA":
                    bucket["na"] += 1
                elif status == "NOT_SET":
                    bucket["not_set"] += 1

        # Show every active Unit assigned to this BORG/SORG, including Units
        # with zero documents. The previous document-derived department list
        # omitted mapped Units that had no matching document rows.
        visible_departments = Department.objects.filter(
            company=division.company,
            division=division,
            is_active=True,
        ).select_related("company").order_by("name")
        departments = []
        for department in visible_departments:
            dept_counts = dict(per_department.get(
                department.pk, {"total": 0, "valid": 0, "expired": 0, "not_set": 0, "na": 0}
            ))
            dept_counts["valid_pct"] = round(
                dept_counts["valid"] * 100 / dept_counts["total"], 1
            ) if dept_counts["total"] else 0
            dept_counts["expired_pct"] = round(
                dept_counts["expired"] * 100 / dept_counts["total"], 1
            ) if dept_counts["total"] else 0
            departments.append({"department": department, **dept_counts})

        document_rows = []
        for document in sorted(docs_list, key=lambda item: item.name):
            assigned_departments = sorted(
                (
                    department for department in document.departments.all()
                    if department.pk in mapped_department_set and department.is_active
                ),
                key=lambda department: (department.name, department.pk),
            )
            if assigned_departments:
                document_rows.extend(
                    {"document": document, "department": department}
                    for department in assigned_departments
                )
            else:
                document_rows.append({"document": document, "department": None})
        return render(request, "dashboard/division_head_dashboard.html", {
            "company": division.company, "division": division, "counts": counts,
            "departments": departments,
            "documents": document_rows,
            "scope_label": "Documents visible in your Document Register",
        })

    if user.role == "UORM":
        company = get_object_or_404(Company, pk=user.company_id, is_active=True)
        department = get_object_or_404(Department, pk=user.department_id, company=company)
        docs = approved.filter(departments=department).distinct()
        counts = _status_counts(docs)
        classified = counts["valid"] + counts["expired"]
        counts["valid_pct"] = round(counts["valid"] * 100 / classified, 1) if classified else 0
        counts["expired_pct"] = round(counts["expired"] * 100 / classified, 1) if classified else 0
        categories = _category_summary(docs)
        pie_valid = counts["valid_pct"]
        document_rows = docs.order_by("name")
        return render(request, "dashboard/user_dashboard.html", {
            "company": company, "department": department, "counts": counts,
            "categories": categories, "pie_valid": pie_valid,
            "pie_expired": counts["expired_pct"], "documents": document_rows,
            "scope_label": "Your assigned department",
        })

    if user.role == "HOD":
        from accounts.models import RolePermissionSettings
        global_read = RolePermissionSettings.current().team_erm_global_read
        companies = Company.objects.filter(is_active=True).order_by("name")
        if not global_read:
            # SEC-16: when the PoRR Desk switches off Team ERM global read, the
            # dashboard is limited to the user's own company and department too.
            companies = companies.filter(pk=user.company_id)
        company_summaries = []
        for company in companies:
            # Match Team ERM's register scope: all non-deleted, non-discontinued
            # documents, regardless of workflow status.
            docs = Document.objects.filter(
                company=company,
                is_deleted=False,
                is_discontinued=False,
            ).prefetch_related("departments")
            if not global_read:
                docs = docs.filter(departments=user.department_id).distinct()
            # Team ERM's Document Register displays one row per department
            # assignment. The company dashboard must use the same counting
            # basis so its totals and status counts reconcile with that register.
            company_summaries.append({
                "company": company,
                **_assignment_status_counts(docs),
            })
        return render(request, "dashboard/hod_dashboard.html", {
            "company_summaries": company_summaries,
            "scope_label": ("Company-wide dashboard and summary only" if global_read
                            else "Your department only (company-wide view is switched off)"),
        })

    # Super Admin and PoRR Desk must reconcile with Document Register.
    # The register counts each document-to-department assignment, and includes
    # every non-deleted, non-discontinued workflow state.
    register_docs = _register_documents()

    companies = Company.objects.filter(is_active=True).order_by("name")
    selected_company = None
    company_id = clean_id(request.GET.get("company"))
    if company_id:
        selected_company = get_object_or_404(companies, pk=company_id)
    company_cards = []
    for company in companies:
        docs = register_docs.filter(company=company)
        counts = _assignment_status_counts(docs)
        classified = counts["valid"] + counts["expired"]
        counts["valid_pct"] = round(counts["valid"] * 100 / classified, 1) if classified else 0
        counts["expired_pct"] = round(counts["expired"] * 100 / classified, 1) if classified else 0
        company_cards.append({"company": company, **counts})
    chart_docs = register_docs.filter(company=selected_company) if selected_company else register_docs
    chart_categories = _assignment_category_summary(chart_docs)
    departments = _department_summary(selected_company) if selected_company else []
    return render(request, "dashboard/admin_dashboard.html", {
        "company_cards": company_cards,
        "selected_company": selected_company,
        "departments": departments,
        "categories": chart_categories,
        "scope_label": "All-company administration",
    })


from .reporting import report_download


@login_required
def dismiss_expiry_notification(request, pk):
    from django.shortcuts import get_object_or_404, redirect
    from django.views.decorators.http import require_POST
    from .models import ExpiryNotification
    if request.method != "POST":
        raise PermissionDenied
    notification = get_object_or_404(ExpiryNotification, pk=pk, recipient=request.user)
    notification.is_dismissed = True
    notification.dismissed_at = timezone.now()
    notification.save(update_fields=["is_dismissed", "dismissed_at"])
    return redirect("dashboard")
