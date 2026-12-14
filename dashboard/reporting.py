from datetime import date
from io import BytesIO
from copy import copy

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.db.models import Prefetch, Case, When, Value, IntegerField

from organization.models import Company, Department, Division
from documents.models import Document
from porr_project.excel_safety import neutralize_formulas
from porr_project.input_validation import clean_date, clean_ids
from porr_project.export_limits import export_refusal
from porr_project.pagination import paginate



def _company_display_name(company):
    """Return the organisation's report-facing company label, e.g. IDLC FPLC."""
    code = (getattr(company, "code", "") or "").strip().upper()
    return f"IDLC {code}" if code else (getattr(company, "name", "") or "—")


def _base_queryset():
    return Document.objects.filter(
        workflow_status=Document.WorkflowStatus.APPROVED,
        is_deleted=False,
        is_discontinued=False,
    ).select_related("company").prefetch_related("departments").distinct()


def _sorted_departments(document, keep):
    """
    Return the document's departments that satisfy ``keep``, ordered by name.

    Works on the departments already prefetched by ``_base_queryset`` instead of
    running ``document.departments.filter(...)`` — which issued one extra SQL
    query per document (the N+1 pattern: 1,000+ queries for one report page).
    """
    return sorted(
        (department for department in document.departments.all() if keep(department)),
        key=lambda department: (department.name, department.pk),
    )


def _validity_status(document, today):
    if document.validity_mode == Document.ValidityMode.NA:
        return "NA"
    if not document.validity_date:
        return "NOT_SET"
    return "EXPIRED" if document.validity_date < today else "VALID"


def _format_percentage(value):
    """Format report percentages consistently, accepting numbers or preformatted strings."""
    if value is None or value == "":
        numeric_value = 0.0
    elif isinstance(value, str):
        # Summary builders already format percentages for the dashboard. Export
        # paths may receive that formatted value again, e.g. "0.0%".
        cleaned = value.strip().replace(",", "")
        if cleaned.endswith("%"):
            cleaned = cleaned[:-1].strip()
        numeric_value = float(cleaned or 0)
    else:
        numeric_value = float(value)
    return f"{numeric_value:.1f}%"


def _aging_status(document, today):
    if document.validity_mode == Document.ValidityMode.NA:
        return "N/A"
    if not document.validity_date:
        return "Not Set"
    days = (document.validity_date - today).days
    if days > 0:
        return f"{days} Days Remaining"
    if days == 0:
        return "Expires Today"
    return f"{abs(days)} Days Overdue"


def _apply_filters(request):
    user = request.user
    today = timezone.localdate()  # Asia/Dhaka "today", not the server clock
    companies = Company.objects.filter(is_active=True).annotate(
        report_order=Case(
            When(code__iexact="FPLC", then=Value(0)),
            When(code__iexact="AML", then=Value(1)),
            When(code__iexact="IL", then=Value(2)),
            When(code__iexact="SL", then=Value(3)),
            default=Value(4), output_field=IntegerField(),
        )
    ).order_by("report_order", "code")
    departments = Department.objects.filter(is_active=True).select_related("company").order_by("company__code", "name")
    # Keep complete active choices for the filter UI. The `companies` and
    # `departments` querysets may be narrowed below for report scope only.
    company_choices = companies
    department_choices = departments
    report_companies = companies
    qs = _base_queryset()

    company_ids = clean_ids(request.GET.getlist("company"))
    department_ids = clean_ids(request.GET.getlist("department"))
    types = request.GET.getlist("document_type")
    statuses = request.GET.getlist("status")
    allowed_report_types = {"category", "unit", "details"}
    # Overall Company-wise Summary is not available to UORM users.
    if user.role not in {"DIVISION_HEAD", "UORM"}:
        allowed_report_types.add("overall")
    report_types = [x for x in request.GET.getlist("report_type") if x in allowed_report_types]
    from accounts.models import RolePermissionSettings
    permission_settings = RolePermissionSettings.current()
    # Team ERM with global read access selects the report sections manually,
    # using the same Report Type multi-select as other authorized roles.
    team_erm_global_read = user.role == "HOD" and permission_settings.team_erm_global_read
    # A report is generated only after the user actively selects at least one
    # available filter. UORM/HoD company and department are fixed access scopes,
    # not user selections.
    # Team ERM (HOD role) with global-read permission must actively select
    # at least one company or department, just like the Admin report filters.
    if user.role == "UORM" or user.role == "DIVISION_HEAD":
        report_ready = bool(report_types)
    elif user.role == "HOD":
        report_ready = bool(report_types and (company_ids or department_ids)) if team_erm_global_read else bool(report_types)
    else:
        report_ready = bool(report_types and (company_ids or department_ids))
    from_date_raw = request.GET.get("from_date", "")
    to_date_raw = request.GET.get("to_date", "")
    division = None
    if user.role == "HOD" and not permission_settings.team_erm_report_download:
        raise PermissionDenied("Team ERM report download is disabled by the administrator.")
    if user.role == "DIVISION_HEAD" and not permission_settings.borg_sorg_report_download:
        raise PermissionDenied("BORG/SORG report download is disabled by the administrator.")

    if user.role == "UORM" or (user.role == "HOD" and not permission_settings.team_erm_global_read):
        if not user.company_id or not user.department_id:
            raise PermissionDenied("Your account does not have a company and department assignment.")
        company_ids = [str(user.company_id)]
        department_ids = [str(user.department_id)]
        qs = qs.filter(company_id=user.company_id, departments__id=user.department_id)
        companies = companies.filter(pk=user.company_id)
        company_choices = companies
        report_companies = companies
        departments = departments.filter(pk=user.department_id)
        department_choices = departments
    elif user.role == "DIVISION_HEAD" and not permission_settings.borg_sorg_global_read:
        if not user.division_id:
            raise PermissionDenied("Your account does not have a Division assignment.")
        division = Division.objects.filter(pk=user.division_id, is_active=True).select_related("company").first()
        if not division:
            raise PermissionDenied("Your assigned Division is inactive or unavailable.")
        company_ids = [str(division.company_id)]
        companies = companies.filter(pk=division.company_id)
        company_choices = companies
        report_companies = companies
        departments = Department.objects.filter(
            company_id=division.company_id, division=division, is_active=True
        ).select_related("company").order_by("name")
        department_choices = departments
        allowed_department_ids = list(departments.values_list("id", flat=True))
        department_ids = [x for x in department_ids if x.isdigit() and int(x) in allowed_department_ids]
        qs = qs.filter(
            company_id=division.company_id,
            departments__division=division,
            departments__company_id=division.company_id,
            departments__is_active=True,
        )
        if department_ids:
            qs = qs.filter(
                departments__id__in=department_ids,
                departments__division=division,
                departments__company_id=division.company_id,
                departments__is_active=True,
            )
    else:
        if company_ids:
            valid_company_ids = list(companies.filter(pk__in=company_ids).values_list("id", flat=True))
            company_ids = [str(x) for x in valid_company_ids]
            qs = qs.filter(company_id__in=valid_company_ids)
            companies = companies.filter(pk__in=valid_company_ids)
            departments = departments.filter(company_id__in=valid_company_ids)
        if department_ids:
            valid_department_ids = list(departments.filter(pk__in=department_ids).values_list("id", flat=True))
            department_ids = [str(x) for x in valid_department_ids]
            qs = qs.filter(departments__id__in=valid_department_ids)
            if not company_ids:
                department_company_ids = list(
                    Department.objects.filter(pk__in=valid_department_ids)
                    .values_list("company_id", flat=True).distinct()
                )
                companies = companies.filter(pk__in=department_company_ids)
        report_companies = companies

    valid_types = {key for key, _ in Document.DocumentType.choices}
    types = [x for x in types if x in valid_types]
    if types:
        qs = qs.filter(document_type__in=types)

    from_date = clean_date(from_date_raw)
    to_date = clean_date(to_date_raw)
    if from_date:
        qs = qs.filter(approval_date__gte=from_date)
    if to_date:
        qs = qs.filter(approval_date__lte=to_date)

    records = list(qs.order_by("company__name", "name").distinct()) if report_ready else []
    wanted_department_ids = {int(x) for x in department_ids} if department_ids else None
    for doc in records:
        doc.report_company_name = _company_display_name(doc.company)
        doc.report_status = _validity_status(doc, today)
        doc.aging_status = _aging_status(doc, today)
        if division:
            # Match the BORG/SORG Document Register scope exactly: each report
            # row represents an active Department/Unit mapped to this BORG/SORG.
            # A document shared with Units outside this BORG/SORG must not add
            # extra report rows or affect its totals.
            doc.report_departments = _sorted_departments(doc, lambda d: (
                d.is_active
                and d.division_id == division.id
                and d.company_id == division.company_id
                and (wanted_department_ids is None or d.pk in wanted_department_ids)
            ))
        elif user.role == "UORM":
            doc.report_departments = [user.department]
        elif wanted_department_ids:
            doc.report_departments = _sorted_departments(
                doc, lambda d: d.is_active and d.pk in wanted_department_ids
            )
        else:
            doc.report_departments = _sorted_departments(doc, lambda d: d.is_active)

    valid_statuses = {"VALID", "EXPIRED", "NA"}
    statuses = [x for x in statuses if x in valid_statuses]
    # An explicitly selected status scopes every report section, not only Details.
    if statuses:
        records = [doc for doc in records if doc.report_status in statuses]

    # Unit-wise reporting requires an explicit department selection.
    unit_selection_missing = "unit" in report_types and not department_ids
    show_unit = "unit" in report_types and bool(department_ids)

    detail_records = []
    if "details" in report_types and statuses:
        detail_source_records = [doc for doc in records if doc.report_status in statuses]
        for document in detail_source_records:
            departments_for_rows = list(getattr(document, "report_departments", []))
            if departments_for_rows:
                for department in departments_for_rows:
                    row_document = copy(document)
                    row_document.report_department = department
                    detail_records.append(row_document)
            else:
                row_document = copy(document)
                row_document.report_department = None
                detail_records.append(row_document)

    return {
        "companies": company_choices, "report_companies": report_companies,
        "departments": department_choices, "records": records,
        "detail_records": detail_records,
        "selected_companies": company_ids, "selected_departments": department_ids,
        "selected_types": types, "selected_statuses": statuses,
        "selected_company": company_ids[0] if len(company_ids) == 1 else "",
        "selected_department": department_ids[0] if len(department_ids) == 1 else "",
        "selected_type": types[0] if len(types) == 1 else "",
        "selected_status": statuses[0] if len(statuses) == 1 else "",
        "from_date": from_date_raw, "to_date": to_date_raw, "today": today,
        "report_ready": report_ready,
        "selected_report_types": report_types,
        "show_overall": "overall" in report_types,
        "show_category": "category" in report_types,
        "show_unit": show_unit,
        "unit_selection_missing": unit_selection_missing,
        "details_status_missing": "details" in report_types and not statuses,
        "show_details": "details" in report_types,
        "report_type_choices": (
            [("category", "Documents Category-wise Summary"),
             ("unit", "Unit Wise Summary"),
             ("details", "Documents Details")]
            if user.role in {"DIVISION_HEAD", "UORM"} else
            [("overall", "Overall Company-wise Summary"),
             ("category", "Documents Category-wise Summary"),
             ("unit", "Unit Wise Summary"),
             ("details", "Documents Details")]
        ),
        "is_hod": user.role == "HOD", "is_division_head": user.role == "DIVISION_HEAD",
        "can_select_report_scope": (
            user.role in {"ADMIN", "SUPER_ADMIN"} or
            (user.role == "HOD" and permission_settings.team_erm_global_read)
        ),
        "is_team_erm_global": team_erm_global_read,
        "division": division, "selected_division": division,
    }


def _build_summary(records, today):
    total = len(records)
    valid = sum(1 for d in records if d.report_status == "VALID")
    expired = sum(1 for d in records if d.report_status == "EXPIRED")
    not_set = sum(1 for d in records if d.report_status == "NOT_SET")
    na = sum(1 for d in records if d.report_status == "NA")
    categories = []
    for key, label in Document.DocumentType.choices:
        group = [d for d in records if d.document_type == key]
        categories.append({
            "key": key, "label": label, "total": len(group),
            "valid": sum(1 for d in group if d.report_status == "VALID"),
            "expired": sum(1 for d in group if d.report_status == "EXPIRED"),
            "expired_pct": round(sum(1 for d in group if d.report_status == "EXPIRED") * 100 / len(group), 1) if group else 0,
            "not_set": sum(1 for d in group if d.report_status == "NOT_SET"),
            "na": sum(1 for d in group if d.report_status == "NA"),
        })
    return {
        "total": total, "valid": valid, "expired": expired, "not_set": not_set, "na": na,
        "valid_pct": round(valid * 100 / total, 1) if total else 0,
        "expired_pct": round(expired * 100 / total, 1) if total else 0,
        "categories": categories,
    }



def _expand_department_assignments(records):
    """Return one report row per active department assignment.

    A common document assigned to four departments contributes four assignment
    rows to operational summaries, while the source Document remains unique.
    """
    expanded = []
    for document in records:
        assigned = list(getattr(document, "report_departments", []))
        if not assigned:
            row = copy(document)
            row.report_department = None
            expanded.append(row)
            continue
        for department in assigned:
            row = copy(document)
            row.report_department = department
            row.report_departments = [department]
            expanded.append(row)
    return expanded


def _build_scoped_company_sections(records, companies, today, user, selected_department_ids=None, selected_types=None):
    """Build company-separated category and unit summaries within the already-authorized record scope."""
    sections = []
    selected_department_ids = {int(value) for value in (selected_department_ids or []) if str(value).isdigit()}
    selected_types = set(selected_types or [])
    company_map = {company.id: company for company in companies}
    # Include all selected/authorized companies even when they currently have no matching documents.
    for company in sorted(company_map.values(), key=lambda item: item.name):
        company_unique_records = [doc for doc in records if doc.company_id == company.id]
        company_records = _expand_department_assignments(company_unique_records)
        category_summary = _build_summary(company_records, today)
        if selected_types:
            category_summary["categories"] = [
                item for item in category_summary["categories"] if item["key"] in selected_types
            ]
        unit_rows = []
        if user.role == "DIVISION_HEAD":
            allowed_departments = Department.objects.filter(
                company=company, division=user.division, is_active=True
            ).order_by("name")
        elif user.role in {"UORM", "HOD"}:
            allowed_departments = Department.objects.filter(
                pk=user.department_id, company=company, is_active=True
            )
        else:
            allowed_departments = Department.objects.filter(
                company=company, is_active=True
            ).order_by("name")

        if selected_department_ids:
            allowed_departments = allowed_departments.filter(id__in=selected_department_ids)
        for department in allowed_departments:
            unit_records = [
                doc for doc in company_records
                if department.id in [d.id for d in getattr(doc, "report_departments", [])]
            ]
            counts = _build_summary(unit_records, today)
            unit_rows.append({
                "department": department,
                **counts,
                "valid_pct": _format_percentage(counts["valid"] * 100 / counts["total"] if counts["total"] else 0),
                "expired_pct": _format_percentage(counts["expired"] * 100 / counts["total"] if counts["total"] else 0),
            })
        unit_total_count = sum(row["total"] for row in unit_rows)
        unit_valid_count = sum(row["valid"] for row in unit_rows)
        unit_expired_count = sum(row["expired"] for row in unit_rows)
        unit_na_count = sum(row["na"] for row in unit_rows)
        unit_total = {
            "total": unit_total_count,
            "valid": unit_valid_count,
            "expired": unit_expired_count,
            "na": unit_na_count,
            "expired_pct": round(unit_expired_count * 100 / unit_total_count, 1) if unit_total_count else 0,
        }
        sections.append({
            "company": company,
            "company_name": _company_display_name(company),
            "summary": _build_summary(company_records, today),
            "categories": category_summary["categories"],
            "category_total": category_summary,
            "units": unit_rows,
            "unit_total": unit_total,
        })
    return sections

def _report_header_metadata(context, request):
    company_label = "All Companies"
    selected_company_ids = context.get("selected_companies", [])
    if selected_company_ids:
        selected_companies = Company.objects.filter(pk__in=selected_company_ids).order_by("name")
        selected_names = [_company_display_name(company) for company in selected_companies]
        if selected_names:
            company_label = ", ".join(selected_names)
    if request.user.role in {"UORM", "HOD"} and request.user.company_id:
        company_label = _company_display_name(request.user.company)

    generated_by = request.user.get_full_name().strip() or request.user.get_username()
    department_label = ""
    division_label = ""
    if request.user.role in {"UORM", "HOD"} and request.user.department_id:
        department_label = request.user.department.name
    if request.user.role == "DIVISION_HEAD" and context.get("division"):
        company_label = _company_display_name(context["division"].company)
        division_label = context["division"].name

    return {
        "company": company_label,
        "division": division_label,
        "generated_by": generated_by,
        "department": department_label,
        "generation_date": context["today"].strftime("%d %B %Y"),
    }


def _export_xlsx(context, request):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    summary = context["summary"]
    metadata = _report_header_metadata(context, request)
    expired_pct = round(summary["expired"] * 100 / summary["total"], 1) if summary["total"] else 0

    wb = Workbook()
    ws = wb.active
    ws.title = "PoRR Report"

    # Header information mirrors the PDF exactly; Department is intentionally omitted.
    ws.append(["Company:", metadata["company"]])
    if metadata.get("division"):
        ws.append(["Division:", metadata["division"]])
    if metadata["department"]:
        ws.append(["Department:", metadata["department"]])
    ws.append(["Generated By:", metadata["generated_by"]])
    ws.append(["Report Generation Date:", metadata["generation_date"]])
    ws.append([])
    title_row = ws.max_row + 1
    ws.append(["Policy Risk Register (PoRR) Report"])
    ws.append([])
    if context.get('show_overall'):
        company_summary_title_row = ws.max_row + 1
        ws.append(["Overall Company-wise Summary"])
        summary_header_row = ws.max_row + 1
        ws.append(["Company", "Total Documents", "Valid Documents", "Expired Documents", "Expire Date N/A", "Expired %"])
        company_summary_start = ws.max_row + 1
        for section in context["company_sections"]:
            s = section["summary"]
            ws.append([section["company_name"], s["total"], s["valid"], s["expired"], s["na"], _format_percentage(s["expired_pct"])])
        ws.append(["Grand Total", summary["total"], summary["valid"], summary["expired"], summary["na"], _format_percentage(summary["expired_pct"])])
        ws.append([])
    summary_table_rows = []
    category_title_rows = []
    unit_title_rows = []
    if context.get("show_category"):
        for section in context["company_sections"]:
            category_title_row = ws.max_row + 1
            category_title_rows.append(category_title_row)
            ws.append([f'{section["company_name"]} Documents Category-wise Summary'])
            category_header_row = ws.max_row + 1
            ws.append(["Document Category", "Total", "Valid", "Expired", "Expire Date N/A", "Expired %"])
            category_start = ws.max_row + 1
            for category in section["categories"]:
                ws.append([category["label"], category["total"], category["valid"], category["expired"], category["na"], _format_percentage(category["expired_pct"])])
            ct = section["category_total"]
            ws.append(["Total", ct["total"], ct["valid"], ct["expired"], ct["na"], _format_percentage(ct["expired_pct"])])
            category_end = ws.max_row
            summary_table_rows.append((category_header_row, category_start, category_end, 3, 4))
            ws.append([])
    if context.get("show_unit"):
        for section in context["company_sections"]:
            unit_title_row = ws.max_row + 1
            unit_title_rows.append(unit_title_row)
            ws.append([f'{section["company_name"]} Unit Wise Summary'])
            unit_header_row = ws.max_row + 1
            ws.append(["Unit / Department", "Total", "Valid", "Expired", "Expire Date N/A", "Expired %"])
            unit_start = ws.max_row + 1
            for unit in section["units"]:
                ws.append([unit["department"].name, unit["total"], unit["valid"], unit["expired"], unit["na"], _format_percentage(unit["expired_pct"])])
            ut = section["unit_total"]
            ws.append(["Total", ut["total"], ut["valid"], ut["expired"], ut["na"], _format_percentage(ut["expired_pct"])])
            summary_table_rows.append((unit_header_row, unit_start, ws.max_row, 3, 4))
            ws.append([])

    detail_title_row = None
    detail_header_row = None
    if context.get("show_details") and context.get("detail_records"):
        ws.append([""])
        detail_title_row = ws.max_row + 1
        ws.append(["Document Details"])
        detail_header_row = ws.max_row + 1
        ws.append(["SL", "Company", "Department", "Document Name", "Document Type",
                   "Version", "Approval Date", "Validity Date", "Status", "Aging Status (Days)"])
        for index, doc in enumerate(context["detail_records"], 1):
            status_label = "Valid" if doc.report_status == "VALID" else ("Expired" if doc.report_status == "EXPIRED" else "N/A")
            ws.append([
                index,
                getattr(doc, "report_company_name", _company_display_name(doc.company)),
                doc.report_department.name if getattr(doc, "report_department", None) else "—",
                doc.name,
                doc.get_document_type_display(),
                doc.version_number or "—",
                doc.approval_date.strftime("%d %b %Y") if doc.approval_date else "—",
                doc.validity_date.strftime("%d %b %Y") if doc.validity_date else "—",
                status_label,
                doc.aging_status,
            ])

    navy = "26354D"
    pale = "F2F5F9"
    thin = Side(style="thin", color="D5DCE5")
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=thin)

    header_rows = {title_row}
    if context.get("show_overall"):
        header_rows.add(summary_header_row)
    if detail_title_row:
        header_rows.add(detail_title_row)
    if detail_header_row:
        header_rows.add(detail_header_row)
    for row_num in header_rows:
        for cell in ws[row_num]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=navy)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    section_title_rows = category_title_rows + unit_title_rows
    if context.get("show_overall"):
        section_title_rows.append(company_summary_title_row)
    for row_num in section_title_rows:
        ws.merge_cells(start_row=row_num, start_column=1, end_row=row_num, end_column=6)
        ws.cell(row_num, 1).font = Font(bold=True, color=navy, size=12)
        ws.cell(row_num, 1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    # Style company, category and unit table header rows and totals.
    for header_row, start_row, end_row, valid_col, expired_col in summary_table_rows:
        for cell in ws[header_row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=navy)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if end_row >= start_row:
            for col in range(1, ws.max_column + 1):
                ws.cell(end_row, col).font = Font(bold=True)
                ws.cell(end_row, col).fill = PatternFill("solid", fgColor=pale)
            for row_num in range(start_row, end_row + 1):
                ws.cell(row_num, valid_col).font = Font(color="198754", bold=True)
                ws.cell(row_num, expired_col).font = Font(color="DC3545", bold=True)
                ws.cell(row_num, 6).font = Font(color="DC3545", bold=True)
    if detail_title_row:
        ws.merge_cells(start_row=detail_title_row, start_column=1, end_row=detail_title_row, end_column=10)
        ws.cell(detail_title_row, 1).alignment = Alignment(horizontal="left", vertical="center")
    if detail_header_row:
        for row_num in range(detail_header_row + 1, ws.max_row + 1):
            status_cell = ws.cell(row_num, 9)
            if status_cell.value == "Valid":
                status_cell.font = Font(color="198754", bold=True)
            elif status_cell.value == "Expired":
                status_cell.font = Font(color="DC3545", bold=True)
    if context.get("show_overall"):
        company_summary_end = company_summary_start + len(context["company_sections"])
        summary_row_numbers = range(company_summary_start, company_summary_end + 1)
    else:
        company_summary_end = 0
        summary_row_numbers = []
    for row_num in summary_row_numbers:
        ws.cell(row_num, 3).font = Font(color="198754", bold=True)
        ws.cell(row_num, 4).font = Font(color="DC3545", bold=True)
        ws.cell(row_num, 6).font = Font(color="DC3545", bold=True)
        if row_num == company_summary_end:
            for cell in ws[row_num]:
                cell.font = Font(bold=True)
                cell.fill = PatternFill("solid", fgColor=pale)
            ws.cell(row_num, 6).font = Font(color="DC3545", bold=True)
    metadata_rows = 2 + (1 if metadata.get("division") else 0) + (1 if metadata["department"] else 0)
    for row_num in range(1, metadata_rows + 1):
        ws.cell(row_num, 1).font = Font(bold=True, color=navy)
    ws.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=10)
    ws.cell(title_row, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[title_row].height = 26

    widths = [30, 22, 28, 36, 22, 12, 18, 18, 14, 24]
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width

    neutralize_formulas(wb)  # SEC-06: user text must never become a live formula
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="PoRR_Report.xlsx"'
    return response


def _export_pdf(context, request):
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

    class NumberedCanvas(canvas.Canvas):
        """Add a consistent confidentiality footer and Page X of Y to every page."""
        def __init__(self, *args, **kwargs):
            canvas.Canvas.__init__(self, *args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self.saveState()
                self.setFont("Helvetica", 8)
                self.setFillColor(colors.HexColor("#687386"))
                self.drawString(10*mm, 6*mm, "Internal Use Only – IDLC")
                self.drawRightString(
                    landscape(A4)[0] - 10*mm, 6*mm,
                    f"Page {self._pageNumber} of {total_pages}",
                )
                self.restoreState()
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

    output = BytesIO()
    page_width, page_height = landscape(A4)
    page_margin = 10 * mm
    doc_template = SimpleDocTemplate(
        output, pagesize=(page_width, page_height),
        rightMargin=page_margin, leftMargin=page_margin,
        topMargin=page_margin, bottomMargin=page_margin,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="PoRRTitle", parent=styles["Title"], alignment=TA_CENTER,
        textColor=colors.HexColor("#26354d"), spaceAfter=2*mm,
    ))
    styles.add(ParagraphStyle(
        name="PoRRCell", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=7, leading=9, spaceAfter=0, spaceBefore=0,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="PoRRHeaderCell", parent=styles["PoRRCell"],
        fontName="Helvetica-Bold", textColor=colors.white, alignment=TA_CENTER,
    ))
    styles.add(ParagraphStyle(
        name="PoRRSectionHeading", parent=styles["Heading2"],
        alignment=TA_CENTER, textColor=colors.HexColor("#26354d"),
        fontName="Helvetica-Bold", fontSize=12, leading=15,
        spaceBefore=4*mm, spaceAfter=3*mm,
    ))

    metadata = _report_header_metadata(context, request)
    summary = context["summary"]
    expired_pct = round(summary["expired"] * 100 / summary["total"], 1) if summary["total"] else 0
    # Report metadata appears in the upper-left corner, with generation
    # details first as requested. Keep company/division/department context below.
    story = [
        Paragraph(f"<b>Report Generation Date:</b> {escape(str(metadata['generation_date']))}", styles["Normal"]),
        Paragraph(f"<b>Generated By:</b> {escape(metadata['generated_by'])}", styles["Normal"]),
        Paragraph(f"<b>Company:</b> {escape(metadata['company'])}", styles["Normal"]),
    ]
    if metadata.get("division"):
        story.append(Paragraph(f"<b>Division:</b> {escape(metadata['division'])}", styles["Normal"]))
    if metadata.get("department"):
        story.append(Paragraph(f"<b>Department:</b> {escape(metadata['department'])}", styles["Normal"]))
    story += [
        Spacer(1, 4*mm),
        Paragraph("Policy Risk Register (PoRR) Report", styles["PoRRTitle"]),
        Spacer(1, 4*mm),
    ]

    if context.get('show_overall'):
        company_summary_data = [[
            Paragraph("Company", styles["PoRRHeaderCell"]),
            Paragraph("Total Documents", styles["PoRRHeaderCell"]),
            Paragraph("Valid Documents", styles["PoRRHeaderCell"]),
            Paragraph("Expired Documents", styles["PoRRHeaderCell"]),
            Paragraph("Expire Date N/A", styles["PoRRHeaderCell"]),
            Paragraph("Expired %", styles["PoRRHeaderCell"]),
        ]]
        for section in context["company_sections"]:
            s = section["summary"]
            company_summary_data.append([
                Paragraph(escape(section["company_name"]), styles["PoRRCell"]),
                str(s["total"]), str(s["valid"]), str(s["expired"]), str(s["na"]),
                _format_percentage(s["expired_pct"]),
            ])
        company_summary_data.append([
            Paragraph("<b>Grand Total</b>", styles["PoRRCell"]),
            str(summary["total"]), str(summary["valid"]), str(summary["expired"]),
            str(summary["na"]), _format_percentage(summary["expired_pct"]),
        ])
        company_summary_table = Table(company_summary_data, repeatRows=1,
            colWidths=[58*mm, 43*mm, 43*mm, 43*mm, 45*mm, 45*mm], hAlign="LEFT")
        company_summary_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26354d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("TEXTCOLOR", (2, 1), (2, -1), colors.HexColor("#198754")),
            ("TEXTCOLOR", (3, 1), (3, -1), colors.HexColor("#dc3545")),
            ("TEXTCOLOR", (5, 1), (5, -1), colors.HexColor("#dc3545")),
            ("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#d5dce5")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story += [Paragraph("Overall Company-wise Summary", styles["PoRRSectionHeading"]), company_summary_table, Spacer(1, 5*mm)]

    if context.get("show_category"):
        for section in context["company_sections"]:
            story.append(Paragraph(escape(section["company_name"] + " Documents Category-wise Summary"), styles["PoRRSectionHeading"]))
            category_data = [[
                Paragraph("Document Category", styles["PoRRHeaderCell"]),
                Paragraph("Total", styles["PoRRHeaderCell"]),
                Paragraph("Valid", styles["PoRRHeaderCell"]),
                Paragraph("Expired", styles["PoRRHeaderCell"]),
                Paragraph("Expire Date N/A", styles["PoRRHeaderCell"]),
                Paragraph("Expired %", styles["PoRRHeaderCell"]),
            ]]
            for category in section["categories"]:
                category_data.append([
                    Paragraph(escape(category["label"]), styles["PoRRCell"]), str(category["total"]),
                    str(category["valid"]), str(category["expired"]), str(category["na"]),
                    _format_percentage(category["expired_pct"]),
                ])
            ct = section["category_total"]
            category_data.append([
                Paragraph("<b>Total</b>", styles["PoRRCell"]), str(ct["total"]), str(ct["valid"]),
                str(ct["expired"]), str(ct["na"]), _format_percentage(ct["expired_pct"]),
            ])
            cat_table = Table(category_data, repeatRows=1,
                colWidths=[90*mm, 30*mm, 30*mm, 30*mm, 45*mm, 31*mm], hAlign="LEFT")
            cat_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26354d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("TEXTCOLOR", (2, 1), (2, -1), colors.HexColor("#198754")),
                ("TEXTCOLOR", (3, 1), (3, -1), colors.HexColor("#dc3545")),
                ("TEXTCOLOR", (5, 1), (5, -1), colors.HexColor("#dc3545")),
                ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#d5dce5")),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]))
            story += [cat_table, Spacer(1, 4*mm)]

    if context.get("show_unit"):
        for section in context["company_sections"]:
            story.append(Paragraph(escape(section["company_name"] + " Unit Wise Summary"), styles["PoRRSectionHeading"]))
            unit_data = [[
                Paragraph("Unit / Department", styles["PoRRHeaderCell"]),
                Paragraph("Total", styles["PoRRHeaderCell"]),
                Paragraph("Valid", styles["PoRRHeaderCell"]),
                Paragraph("Expired", styles["PoRRHeaderCell"]),
                Paragraph("Expire Date N/A", styles["PoRRHeaderCell"]),
                Paragraph("Expired %", styles["PoRRHeaderCell"]),
            ]]
            for unit in section["units"]:
                unit_data.append([
                    Paragraph(escape(unit["department"].name), styles["PoRRCell"]),
                    str(unit["total"]), str(unit["valid"]),
                    str(unit["expired"]), str(unit["na"]), _format_percentage(unit["expired_pct"]),
                ])
            ut = section["unit_total"]
            unit_data.append([
                Paragraph("<b>Total</b>", styles["PoRRCell"]), str(ut["total"]), str(ut["valid"]),
                str(ut["expired"]), str(ut["na"]), _format_percentage(ut["expired_pct"]),
            ])
            unit_table = Table(unit_data, repeatRows=1,
                colWidths=[112*mm, 25*mm, 25*mm, 25*mm, 43*mm, 29*mm], hAlign="LEFT")
            unit_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26354d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("TEXTCOLOR", (2, 1), (2, -1), colors.HexColor("#198754")),
                ("TEXTCOLOR", (3, 1), (3, -1), colors.HexColor("#dc3545")),
                ("TEXTCOLOR", (5, 1), (5, -1), colors.HexColor("#dc3545")),
                ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#d5dce5")),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]))
            story += [unit_table, Spacer(1, 5*mm)]

    if context.get("show_details") and context.get("detail_records"):
        story.append(Paragraph("Document Details", styles["PoRRSectionHeading"]))
        detail_data = [[
            Paragraph("SL", styles["PoRRHeaderCell"]),
            Paragraph("Company", styles["PoRRHeaderCell"]),
            Paragraph("Department", styles["PoRRHeaderCell"]),
            Paragraph("Document Name", styles["PoRRHeaderCell"]),
            Paragraph("Document Type", styles["PoRRHeaderCell"]),
            Paragraph("Version", styles["PoRRHeaderCell"]),
            Paragraph("Approval Date", styles["PoRRHeaderCell"]),
            Paragraph("Validity Date", styles["PoRRHeaderCell"]),
            Paragraph("Status", styles["PoRRHeaderCell"]),
            Paragraph("Aging Status (Days)", styles["PoRRHeaderCell"]),
        ]]
        for index, doc in enumerate(context["detail_records"], 1):
            status_label = "Valid" if doc.report_status == "VALID" else ("Expired" if doc.report_status == "EXPIRED" else "N/A")
            detail_data.append([
                str(index),
                Paragraph(escape(getattr(doc, "report_company_name", _company_display_name(doc.company))), styles["PoRRCell"]),
                Paragraph(escape(doc.report_department.name if getattr(doc, "report_department", None) else "—"), styles["PoRRCell"]),
                Paragraph(escape(doc.name or "—"), styles["PoRRCell"]),
                Paragraph(escape(doc.get_document_type_display()), styles["PoRRCell"]),
                Paragraph(escape(doc.version_number or "—"), styles["PoRRCell"]),
                doc.approval_date.strftime("%d %b %Y") if doc.approval_date else "—",
                doc.validity_date.strftime("%d %b %Y") if doc.validity_date else "—",
                Paragraph(
                    f'<font color="{ "#198754" if status_label == "Valid" else "#dc3545" if status_label == "Expired" else "#687386" }">{escape(status_label)}</font>',
                    styles["PoRRCell"],
                ),
                Paragraph(escape(doc.aging_status or "—"), styles["PoRRCell"]),
            ])
        detail_table = Table(detail_data, repeatRows=1,
            colWidths=[9*mm, 25*mm, 36*mm, 42*mm, 31*mm, 14*mm, 25*mm, 25*mm, 18*mm, 30*mm],
            hAlign="LEFT")
        detail_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26354d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#d5dce5")),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 3),
        ]))
        story += [detail_table, Spacer(1, 4*mm)]

    # Place a closing note immediately after the final report section.
    thank_you_style = ParagraphStyle(
        name="PoRRThankYou", parent=styles["Normal"], alignment=TA_CENTER,
        textColor=colors.HexColor("#26354d"), fontName="Helvetica-Bold",
        fontSize=10, leading=13, spaceBefore=5*mm, spaceAfter=2*mm,
    )
    story += [Spacer(1, 3*mm), Paragraph("Thank You", thank_you_style)]

    doc_template.build(story, canvasmaker=NumberedCanvas)
    output.seek(0)
    response = HttpResponse(output.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="PoRR_Report.pdf"'
    return response


def _export_png(context, request):
    """Export the exact PDF report as one vertically combined, multi-page PNG."""
    import pymupdf as fitz  # "fitz" import name is deprecated
    from PIL import Image

    pdf_response = _export_pdf(context, request)
    page_images = []
    with fitz.open(stream=pdf_response.content, filetype="pdf") as pdf_document:
        for page in pdf_document:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            page_image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            page_images.append(page_image)

    if not page_images:
        raise ValueError("The generated report PDF contains no pages.")

    total_height = sum(image.height for image in page_images)
    max_width = max(image.width for image in page_images)
    combined = Image.new("RGB", (max_width, total_height), "white")
    y_offset = 0
    for page_image in page_images:
        x_offset = (max_width - page_image.width) // 2
        combined.paste(page_image, (x_offset, y_offset))
        y_offset += page_image.height

    png_output = BytesIO()
    combined.save(png_output, format="PNG", optimize=True)
    png_output.seek(0)
    response = HttpResponse(png_output.getvalue(), content_type="image/png")
    response["Content-Disposition"] = 'attachment; filename="PoRR_Report.png"'
    return response


@login_required
def report_download(request):
    if request.user.role == "HOD":
        raise PermissionDenied("Team ERM exports documents directly from the Document Register.")
    context = _apply_filters(request)
    # Overall totals are Department-assignment based: a common document
    # linked to multiple departments counts once for each department.
    assignment_records = _expand_department_assignments(context["records"])
    context["summary"] = _build_summary(assignment_records, context["today"])
    context["company_sections"] = _build_scoped_company_sections(
        context["records"], context["report_companies"], context["today"], request.user,
        selected_department_ids=context.get("selected_departments", []),
        selected_types=context.get("selected_types", []),
    ) if context.get("report_ready") else []
    context["document_type_choices"] = Document.DocumentType.choices
    context["company_summaries"] = []
    if request.user.role in {"ADMIN", "SUPER_ADMIN"} and not context["selected_company"]:
        scoped_company_ids = {d.company_id for d in context["records"]}
        for company in context["companies"]:
            if company.id not in scoped_company_ids:
                continue
            company_records = [d for d in context["records"] if d.company_id == company.id]
            company_summaries = _build_summary(company_records, context["today"])
            context["company_summaries"].append({"company": company, **company_summaries})

    export_format = request.GET.get("format", "").lower()
    if context.get("report_ready") and export_format in ("xlsx", "pdf", "png"):
        # SEC-11: cap export size and rate before building anything heavy.
        refusal = export_refusal(request, export_format, len(assignment_records))
        if refusal:
            return refusal
    if context.get("report_ready") and export_format == "xlsx":
        return _export_xlsx(context, request)
    if context.get("report_ready") and export_format == "pdf":
        return _export_pdf(context, request)
    if context.get("report_ready") and export_format == "png":
        return _export_png(context, request)

    return render(request, "dashboard/reports.html", context)


@login_required
def unique_document_list(request):
    """List each active approved Document once, regardless of department mappings."""
    if request.user.role == "UORM":
        raise PermissionDenied("Unique Document List is not available to UORM users.")
    from django.db.models import Prefetch
    from django.utils.html import escape as html_escape

    user = request.user
    today = timezone.localdate()  # Asia/Dhaka "today", not the server clock
    qs = _base_queryset()
    from accounts.models import RolePermissionSettings
    permission_settings = RolePermissionSettings.current()
    if user.role == "HOD" and not permission_settings.team_erm_report_download:
        raise PermissionDenied("Team ERM report download is disabled by the administrator.")
    if user.role == "DIVISION_HEAD" and not permission_settings.borg_sorg_report_download:
        raise PermissionDenied("BORG/SORG report download is disabled by the administrator.")
    if user.role == "UORM" or (user.role == "HOD" and not permission_settings.team_erm_global_read): 
        if not user.company_id or not user.department_id:
            raise PermissionDenied("Your account does not have a company and department assignment.")
        qs = qs.filter(company_id=user.company_id, departments__id=user.department_id)
    elif user.role == "DIVISION_HEAD" and not permission_settings.borg_sorg_global_read:
        if not user.division_id:
            raise PermissionDenied("Your account does not have a Division assignment.")
        division = Division.objects.filter(pk=user.division_id, is_active=True).first()
        if not division:
            raise PermissionDenied("Your assigned Division is inactive or unavailable.")
        qs = qs.filter(company_id=division.company_id, departments__division=division)
    company_ids = clean_ids(request.GET.getlist("company"))
    category_ids = request.GET.getlist("document_type")
    can_filter_companies = user.role in {"ADMIN", "SUPER_ADMIN", "HOD"} or (
        user.role == "DIVISION_HEAD" and permission_settings.borg_sorg_global_read
    )
    if can_filter_companies and company_ids:
        qs = qs.filter(company_id__in=company_ids)
    valid_types = {key for key, _ in Document.DocumentType.choices}
    category_ids = [key for key in category_ids if key in valid_types]
    if category_ids:
        qs = qs.filter(document_type__in=category_ids)
    documents = list(qs.distinct().order_by("company__code", "name"))
    rows = []
    for doc in documents:
        doc.report_company_name = _company_display_name(doc.company)
        doc.report_status = _validity_status(doc, today)
        doc.aging_status = _aging_status(doc, today)
        if user.role == "UORM" or (user.role == "HOD" and not permission_settings.team_erm_global_read):
            depts = _sorted_departments(doc, lambda d: d.is_active and d.pk == user.department_id)
        elif user.role == "DIVISION_HEAD" and not permission_settings.borg_sorg_global_read:
            depts = _sorted_departments(doc, lambda d: d.is_active and d.division_id == user.division_id)
        else:
            depts = _sorted_departments(doc, lambda d: d.is_active)
        doc.report_department_names = ", ".join(d.name for d in depts) or "—"
        rows.append(doc)

    companies = Company.objects.filter(is_active=True).order_by("code")
    context = {
        "documents": rows,
        "companies": companies if user.role in {"ADMIN", "SUPER_ADMIN", "HOD"} or (user.role == "DIVISION_HEAD" and permission_settings.borg_sorg_global_read) else Company.objects.filter(pk=user.company_id),
        "selected_companies": company_ids,
        "selected_types": category_ids,
        "document_type_choices": Document.DocumentType.choices,
        "generated_on": today,
        "unique_total": len(rows),
    }
    export_format = request.GET.get("format", "").lower()
    if export_format in ("xlsx", "pdf", "png"):
        refusal = export_refusal(request, export_format, len(rows))  # SEC-11
        if refusal:
            return refusal
    if export_format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = Workbook()
        ws = wb.active
        ws.title = "Unique Documents"
        ws.append(["Unique Document Register"])
        ws.append(["Generated On", today.strftime("%d %b %Y")])
        ws.append(["Total Unique Documents", len(rows)])
        ws.append([])
        ws.append(["SL", "Company", "Department(s)", "Document Name", "Document Category",
                   "Version", "Approval Date", "Validity Date", "Document Status", "Aging Status (Days)"])
        for idx, doc in enumerate(rows, 1):
            ws.append([idx, doc.report_company_name, doc.report_department_names, doc.name,
                       doc.get_document_type_display(), doc.version_number or "—",
                       doc.approval_date.strftime("%d %b %Y") if doc.approval_date else "—",
                       doc.validity_date.strftime("%d %b %Y") if doc.validity_date else "—",
                       doc.report_status, doc.aging_status])
        for cell in ws[5]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="26354D")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for row in ws.iter_rows(min_row=6):
            for cell in row:
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            if row[8].value == "VALID":
                row[8].font = Font(color="198754", bold=True)
            elif row[8].value == "EXPIRED":
                row[8].font = Font(color="DC3545", bold=True)
        widths = [8, 18, 45, 32, 24, 12, 18, 18, 18, 24]
        from openpyxl.utils import get_column_letter
        for i, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        neutralize_formulas(wb)  # SEC-06: user text must never become a live formula
        out = BytesIO()
        wb.save(out)
        response = HttpResponse(out.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="PoRR_Unique_Documents.xlsx"'
        return response
    if export_format in {"pdf", "png"}:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase import pdfmetrics
        from xml.sax.saxutils import escape
        out = BytesIO()
        pdf = SimpleDocTemplate(out, pagesize=landscape(A4), rightMargin=9*mm, leftMargin=9*mm,
                                topMargin=10*mm, bottomMargin=10*mm)
        styles = getSampleStyleSheet()
        cell_style = ParagraphStyle("UniqueCell", parent=styles["BodyText"], fontSize=7, leading=9)
        title_style = ParagraphStyle("UniqueTitle", parent=styles["Title"], alignment=1, textColor=colors.HexColor("#26354d"))
        data = [[Paragraph(x, cell_style) for x in ["SL", "Company", "Department(s)", "Document Name",
                "Document Category", "Version", "Approval Date", "Validity Date", "Status", "Aging Status (Days)"]]]
        for idx, doc in enumerate(rows, 1):
            data.append([str(idx), Paragraph(escape(doc.report_company_name), cell_style),
                Paragraph(escape(doc.report_department_names), cell_style), Paragraph(escape(doc.name), cell_style),
                Paragraph(escape(doc.get_document_type_display()), cell_style), escape(doc.version_number or "—"),
                doc.approval_date.strftime("%d %b %Y") if doc.approval_date else "—",
                doc.validity_date.strftime("%d %b %Y") if doc.validity_date else "—",
                doc.report_status, Paragraph(escape(doc.aging_status), cell_style)])
        table = Table(data, repeatRows=1, colWidths=[10*mm, 22*mm, 48*mm, 39*mm, 30*mm, 14*mm, 22*mm, 22*mm, 17*mm, 28*mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#26354d")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("GRID", (0,0), (-1,-1), .35, colors.HexColor("#d5dce5")),
            ("ALIGN", (0,0), (-1,-1), "CENTER"), ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("FONTSIZE", (0,0), (-1,-1), 7), ("TOPPADDING", (0,0), (-1,-1), 4),
            ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ]))
        story = [Paragraph("Unique Document Register", title_style),
                 Paragraph(f"Generated: {today.strftime('%d %B %Y')} | Unique Documents: {len(rows)}", styles["Normal"]),
                 Spacer(1, 5*mm), table]
        pdf.build(story)
        pdf_bytes = out.getvalue()
        if export_format == "pdf":
            response = HttpResponse(pdf_bytes, content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="PoRR_Unique_Documents.pdf"'
            return response
        import pymupdf as fitz  # "fitz" import name is deprecated
        from PIL import Image
        with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
            pages = [Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                     for pix in [page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False) for page in document]]
        total_h, max_w = sum(im.height for im in pages), max(im.width for im in pages)
        combined = Image.new("RGB", (max_w, total_h), "white")
        y = 0
        for im in pages:
            combined.paste(im, ((max_w-im.width)//2, y)); y += im.height
        png = BytesIO(); combined.save(png, format="PNG", optimize=True)
        response = HttpResponse(png.getvalue(), content_type="image/png")
        response["Content-Disposition"] = 'attachment; filename="PoRR_Unique_Documents.png"'
        return response
    # Exports above use every row; only the on-screen table is paginated.
    page_obj, page_query = paginate(request, rows)
    context.update({"documents": page_obj.object_list, "page_obj": page_obj, "page_query": page_query})
    return render(request, "documents/unique_document_list.html", context)
