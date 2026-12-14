from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Prefetch
from django.http import FileResponse, Http404, HttpResponse
from django.conf import settings
from io import BytesIO
import logging

from django.core.exceptions import ImproperlyConfigured
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from organization.models import Company, Department
from porr_project.excel_safety import neutralize_formulas
from porr_project.input_validation import clean_id, clean_ids
from porr_project.export_limits import export_refusal
from porr_project.pagination import paginate
from audit.models import AuditEvent
from audit.services import diff, record, snapshot
from .attachment_crypto import InvalidToken, read_attachment, store_attachment
from .forms import DocumentSubmissionForm
from .models import Document, DocumentAttachment


security_logger = logging.getLogger("porr.security")

# Fields captured in the audit trail for document create/edit (SEC-05).
AUDITED_DOCUMENT_FIELDS = [
    "name", "document_type", "criteria", "company_id", "departments", "version_number",
    "policy_owner", "final_approval_authority", "approval_date", "validity_mode",
    "validity_date", "workflow_status",
]


def _delete_stored_files(names):
    """Delete files from storage; used after a rollback or a committed removal."""
    from django.core.files.storage import default_storage
    for name in names:
        try:
            default_storage.delete(name)
        except OSError:
            security_logger.warning("Could not delete stored file %s; remove it manually.", name)


def _record_uploads(request, document, attachments):
    for attachment in attachments:
        record(request, AuditEvent.Action.ATTACHMENT_UPLOAD, attachment,
               description=f"{attachment.original_name} ({attachment.size_bytes} bytes) on document #{document.pk}")


def is_admin(user):
    return user.role in ["ADMIN", "SUPER_ADMIN"]


def visible_documents(user):
    qs = Document.objects.filter(is_deleted=False, is_discontinued=False).prefetch_related("departments", "attachments").select_related("company", "submitted_by")
    if user.role == "UORM":
        return qs.filter(departments__id=user.department_id).distinct()
    if user.role == "HOD":
        from accounts.models import RolePermissionSettings
        if RolePermissionSettings.current().team_erm_global_read:
            return qs
        raise PermissionDenied("Team ERM document read access is disabled by the administrator.")
    if user.role == "DIVISION_HEAD":
        from accounts.models import RolePermissionSettings
        permission = RolePermissionSettings.current()
        if permission.borg_sorg_global_read:
            return qs
        if not user.division_id or not user.division.is_active:
            raise PermissionDenied("Your account has no active BORG/SORG assignment.")
        return qs.filter(departments__division_id=user.division_id, departments__is_active=True).distinct()
    if user.role in ("ADMIN", "SUPER_ADMIN"):
        return qs
    # Explicit allow-list: an unexpected role value never falls through to full access.
    raise PermissionDenied


def _prefetch_register_departments(queryset, department_queryset):
    """
    Replace the default departments prefetch with a scoped one.
    visible_documents() already prefetches departments; clearing the previous
    prefetch lookups avoids Django's conflicting Prefetch ValueError.
    """
    return queryset.prefetch_related(None).prefetch_related(
        Prefetch("departments", queryset=department_queryset),
        "attachments",
    )


def _apply_register_status_filter(queryset, selected_statuses):
    """Apply Team ERM document validity status selections to a document queryset."""
    from datetime import date
    selected = set(selected_statuses or [])
    allowed = {"VALID", "EXPIRED", "NA"}
    selected &= allowed
    if not selected:
        return queryset

    today = timezone.localdate()
    status_query = Q(pk__in=[])
    if "VALID" in selected:
        status_query |= Q(
            workflow_status=Document.WorkflowStatus.APPROVED,
            validity_mode__in=[Document.ValidityMode.MANUAL, Document.ValidityMode.TWO_YEARS],
            validity_date__gte=today,
        )
    if "EXPIRED" in selected:
        status_query |= Q(
            workflow_status=Document.WorkflowStatus.APPROVED,
            validity_mode__in=[Document.ValidityMode.MANUAL, Document.ValidityMode.TWO_YEARS],
            validity_date__lt=today,
        )
    if "NA" in selected:
        status_query |= Q(
            workflow_status=Document.WorkflowStatus.APPROVED,
            validity_mode=Document.ValidityMode.NA,
        )
    return queryset.filter(status_query)


@login_required
def document_list(request):
    documents = visible_documents(request.user)
    # Super Admin and PoRR Desk see only approved records in the main register.
    # UORM keeps its existing view, including its own pending/rejected submissions.
    if request.user.role in ["ADMIN", "SUPER_ADMIN"]:
        documents = documents.filter(workflow_status=Document.WorkflowStatus.APPROVED)
    elif request.user.role in ["HOD", "DIVISION_HEAD"]:
        # Team ERM and BORG/SORG are read-only roles: they must only see
        # approved documents, never other users' pending or rejected drafts.
        documents = documents.filter(workflow_status=Document.WorkflowStatus.APPROVED)
    elif request.user.role == "UORM":
        documents = documents.filter(
            Q(workflow_status=Document.WorkflowStatus.APPROVED) |
            Q(submitted_by=request.user)
        )

    # Team ERM can select multiple companies and departments. Other authorized
    # roles retain their existing single-selection filters.
    selected_company = ""
    selected_department = ""
    selected_company_ids = []
    selected_department_ids = []
    companies = Company.objects.filter(is_active=True).order_by("name")
    all_departments = Department.objects.filter(
        is_active=True
    ).select_related("company").order_by("company__name", "name")
    departments = all_departments

    can_filter_register = request.user.role in ["ADMIN", "SUPER_ADMIN", "HOD"] or (
        request.user.role == "DIVISION_HEAD" and __import__("accounts.models", fromlist=["RolePermissionSettings"]).RolePermissionSettings.current().borg_sorg_global_read
    )
    is_team_erm_read_only = request.user.role == "HOD" and __import__("accounts.models", fromlist=["RolePermissionSettings"]).RolePermissionSettings.current().team_erm_global_read

    if can_filter_register:
        if is_team_erm_read_only:
            valid_company_ids = set(str(pk) for pk in companies.values_list("id", flat=True))
            selected_company_ids = [
                value for value in clean_ids(request.GET.getlist("company"))
                if value in valid_company_ids
            ]
            selected_department_ids = clean_ids(request.GET.getlist("department"))
            if selected_company_ids:
                departments = all_departments.filter(company_id__in=selected_company_ids)
                documents = documents.filter(company_id__in=selected_company_ids)

            valid_department_ids = set(str(pk) for pk in departments.values_list("id", flat=True))
            selected_department_ids = [
                value for value in selected_department_ids if value in valid_department_ids
            ]
            if selected_department_ids and set(selected_department_ids) != valid_department_ids:
                # Apply a department restriction only when the user selected a
                # subset. Selecting every available department is equivalent
                # to "all departments" and must not narrow the company result.
                documents = documents.filter(
                    departments__id__in=selected_department_ids
                ).distinct()
                documents = _prefetch_register_departments(
                    documents,
                    Department.objects.filter(id__in=selected_department_ids),
                )
            elif selected_company_ids:
                documents = _prefetch_register_departments(
                    documents,
                    Department.objects.filter(
                        company_id__in=selected_company_ids, is_active=True
                    ),
                )
            selected_statuses = [
                value for value in request.GET.getlist("status")
                if value in {"VALID", "EXPIRED", "NA"}
            ]
            documents = _apply_register_status_filter(documents, selected_statuses)
        else:
            selected_statuses = []
            selected_company = clean_id(request.GET.get("company", ""))
            selected_department = clean_id(request.GET.get("department", ""))
            if selected_company:
                documents = documents.filter(company_id=int(selected_company))
                departments = all_departments.filter(company_id=int(selected_company))
            else:
                selected_company = ""
                departments = all_departments

            if selected_department:
                valid_department = departments.filter(id=int(selected_department)).first()
                if valid_department:
                    documents = documents.filter(departments__id=valid_department.id).distinct()
                    documents = _prefetch_register_departments(
                        documents,
                        Department.objects.filter(id=valid_department.id),
                    )
                else:
                    selected_department = ""
            else:
                selected_department = ""

    if "selected_statuses" not in locals():
        selected_statuses = []

    # BORG/SORG's register rows are limited to active Units mapped to the
    # logged-in BORG/SORG. This keeps its visible rows aligned with its
    # dashboard and report counts, even when a shared document is assigned
    # to departments outside this BORG/SORG.
    if request.user.role == "DIVISION_HEAD":
        from accounts.models import RolePermissionSettings
        if not RolePermissionSettings.current().borg_sorg_global_read:
            if not request.user.division_id:
                raise PermissionDenied("Your account has no assigned BORG/SORG.")
            documents = _prefetch_register_departments(
                documents,
                Department.objects.filter(
                    company_id=request.user.company_id,
                    division_id=request.user.division_id,
                    is_active=True,
                ),
            )

    # Build clean option labels from the stored master-data name.
    # Department code is not appended a second time; company abbreviations are spaced.
    department_filter_options = []
    for department in departments:
        label = (department.name or "").strip()
        code_suffix = f" ({department.code})"
        if label.upper().endswith(code_suffix.upper()):
            label = label[:-len(code_suffix)].rstrip()

        # Normalize company abbreviations already embedded in master department names.
        label = (
            label.replace("IDLCAML", "IDLC AML")
                 .replace("IDLCSL", "IDLC SL")
                 .replace("IDLCIL", "IDLC IL")
        )

        # Append a short company label only when the department name does not
        # already identify its company. This prevents labels such as
        # "... IDLC AML — IDLC AML".
        company_label = {
            "FPLC": "IDLC FPLC",
            "SL": "IDLC SL",
            "IL": "IDLC IL",
            "AML": "IDLC AML",
        }.get(department.company.code, department.company.name)

        normalized_upper = label.upper()
        if company_label.upper() not in normalized_upper:
            label = f"{label} — {company_label}"
        department_filter_options.append({
            "id": department.id,
            "company_id": department.company_id,
            "label": label,
        })

    # Flatten each document-to-department assignment into a visible table row.
    # The serial number must count displayed rows, not parent documents.
    register_rows = []
    for doc in documents:
        assigned_departments = list(doc.departments.all())
        if not assigned_departments:
            if request.user.role != "UORM":
                register_rows.append({
                    "sl": len(register_rows) + 1, "doc": doc, "dept": None
                })
            continue
        for dept in assigned_departments:
            if request.user.role == "UORM" and dept.id != request.user.department_id:
                continue
            register_rows.append({
                "sl": len(register_rows) + 1, "doc": doc, "dept": dept
            })

    # Only the on-screen table is paginated; SL numbers keep counting across pages.
    page_obj, page_query = paginate(request, register_rows)
    return render(request, "documents/document_list.html", {
        "documents": documents,
        "register_rows": page_obj.object_list,
        "page_obj": page_obj,
        "page_query": page_query,
        "companies": companies,
        "departments": departments,
        "department_filter_options": department_filter_options,
        "selected_company": selected_company,
        "selected_department": selected_department,
        "selected_company_ids": selected_company_ids,
        "selected_department_ids": selected_department_ids,
        "selected_statuses": selected_statuses,
        "register_status_options": [
            {"value": "VALID", "label": "Valid"},
            {"value": "EXPIRED", "label": "Expired"},
            {"value": "NA", "label": "Expire Date N/A"},
        ],
        "show_register_filters": can_filter_register,
        "is_team_erm_read_only": is_team_erm_read_only,
    })


def _team_erm_register_export_queryset(request):
    """Return the exact Team ERM-visible register scope for PDF/Excel exports."""
    user = request.user
    if user.role != "HOD":
        raise PermissionDenied("This export is available to Team ERM users only.")
    from accounts.models import RolePermissionSettings
    if not RolePermissionSettings.current().team_erm_global_read:
        raise PermissionDenied("Team ERM document read access is disabled by the administrator.")

    # Keep PDF and Excel exports aligned with the Team ERM on-screen register.
    # Pending and rejected documents must never be included in Team ERM exports.
    documents = visible_documents(user).filter(
        workflow_status=Document.WorkflowStatus.APPROVED
    )
    selected_company_ids = request.GET.getlist("company")
    selected_department_ids = request.GET.getlist("department")

    active_company_ids = set(str(pk) for pk in Company.objects.filter(
        is_active=True
    ).values_list("id", flat=True))
    selected_company_ids = [
        value for value in selected_company_ids
        if value.isdigit() and value in active_company_ids
    ]
    if selected_company_ids:
        documents = documents.filter(company_id__in=selected_company_ids)

    allowed_departments = Department.objects.filter(is_active=True)
    if selected_company_ids:
        allowed_departments = allowed_departments.filter(company_id__in=selected_company_ids)
    active_department_ids = set(str(pk) for pk in allowed_departments.values_list("id", flat=True))
    selected_department_ids = [
        value for value in selected_department_ids
        if value.isdigit() and value in active_department_ids
    ]
    if selected_department_ids and set(selected_department_ids) != active_department_ids:
        documents = documents.filter(
            departments__id__in=selected_department_ids
        ).distinct()
        documents = _prefetch_register_departments(
            documents,
            Department.objects.filter(id__in=selected_department_ids),
        )
    elif selected_company_ids:
        # Only show assignments belonging to the selected companies.
        documents = _prefetch_register_departments(
            documents,
            Department.objects.filter(company_id__in=selected_company_ids, is_active=True),
        )

    selected_statuses = [
        value for value in request.GET.getlist("status")
        if value in {"VALID", "EXPIRED", "NA"}
    ]
    documents = _apply_register_status_filter(documents, selected_statuses)

    rows = []
    for doc in documents.order_by("company__name", "name", "id"):
        assigned_departments = list(doc.departments.all())
        if not assigned_departments:
            rows.append((doc, None))
        else:
            for dept in assigned_departments:
                rows.append((doc, dept))
    return rows


def _register_export_values(doc, dept, sl):
    return [
        sl,
        doc.company.display_name if doc.company_id else "—",
        dept.display_name if dept else "—",
        doc.name or "—",
        doc.get_document_type_display(),
        doc.approval_date.strftime("%d %b %Y") if doc.approval_date else "—",
        doc.validity_date.strftime("%d %b %Y") if doc.validity_date else "—",
        doc.get_workflow_status_display(),
        doc.validity_status.replace("_", " ") if doc.validity_status else "—",
    ]


@login_required
def document_register_export_excel(request):
    rows = _team_erm_register_export_queryset(request)
    refusal = export_refusal(request, "xlsx", len(rows), back_to="/documents/")  # SEC-11
    if refusal:
        return refusal
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Document Register"
    ws.merge_cells("A1:I1")
    ws["A1"] = "Policy Risk Register – Document Register"
    ws["A1"].font = Font(name="Arial", size=15, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="24364B")
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.append([])
    headers = ["SL", "Company", "Department", "Document Name", "Document Category",
               "Approval Date", "Validity Date", "Workflow Status", "Document Status"]
    ws.append(headers)
    header_row = 3
    for cell in ws[header_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24364B")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for index, (doc, dept) in enumerate(rows, 1):
        ws.append(_register_export_values(doc, dept, index))
    widths = [8, 20, 38, 34, 24, 17, 17, 20, 18]
    for col, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    thin = Side(style="thin", color="D9E0E8")
    for row in ws.iter_rows(min_row=4, max_row=ws.max_row, min_col=1, max_col=9):
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.border = Border(bottom=thin)
            if cell.column == 9:
                status = str(cell.value).upper()
                if status == "VALID":
                    cell.font = Font(color="198754", bold=True)
                elif status == "EXPIRED":
                    cell.font = Font(color="DC3545", bold=True)
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:I{ws.max_row}"
    neutralize_formulas(wb)  # SEC-06: user text must never become a live formula
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="PoRR_Document_Register.xlsx"'
    return response


@login_required
def document_register_export_pdf(request):
    rows = _team_erm_register_export_queryset(request)
    refusal = export_refusal(request, "pdf", len(rows), back_to="/documents/")  # SEC-11
    if refusal:
        return refusal
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Flowable

    class NumberedCanvas(canvas.Canvas):
        """Draw confidentiality text and Page X of Y on every page."""
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_pages = len(self._saved_page_states)
            page_width, _ = landscape(A4)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self.saveState()
                self.setFont("Helvetica", 8)
                self.setFillColor(colors.HexColor("#687386"))
                self.drawString(10 * mm, 5 * mm, "Internal Use Only – IDLC")
                self.drawRightString(
                    page_width - 10 * mm, 5 * mm,
                    f"Page {self._pageNumber} of {total_pages}",
                )
                self.restoreState()
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

    class DocumentStatusLabel(Flowable):
        """Compact PDF status label; expired items get a red warning triangle."""
        def __init__(self, status):
            super().__init__()
            self.status = str(status or "—").upper()
            self.font_name = "Helvetica-Bold"
            self.font_size = 7
            self.height = 10
            self.warning = self.status == "EXPIRED"
            self.text_color = colors.HexColor("#DC3545") if self.warning else (
                colors.HexColor("#198754") if self.status == "VALID"
                else colors.HexColor("#687386")
            )
            self.width = stringWidth(self.status, self.font_name, self.font_size)
            if self.warning:
                self.width += 11

        def draw(self):
            x = 0
            if self.warning:
                # Red triangular hazard icon with a white exclamation mark.
                self.canv.setFillColor(colors.HexColor("#DC3545"))
                path = self.canv.beginPath()
                path.moveTo(4, 9)
                path.lineTo(8, 1)
                path.lineTo(0, 1)
                path.close()
                self.canv.drawPath(path, stroke=0, fill=1)
                self.canv.setStrokeColor(colors.white)
                self.canv.setLineWidth(0.9)
                self.canv.line(4, 6.2, 4, 3.5)
                self.canv.setFillColor(colors.white)
                self.canv.circle(4, 2.4, 0.45, stroke=0, fill=1)
                x = 11
            self.canv.setFont(self.font_name, self.font_size)
            self.canv.setFillColor(self.text_color)
            self.canv.drawString(x, 1.5, self.status)


    output = BytesIO()
    page_width, page_height = landscape(A4)
    page_margin = 10 * mm
    doc_template = SimpleDocTemplate(
        output, pagesize=(page_width, page_height),
        rightMargin=page_margin, leftMargin=page_margin,
        topMargin=page_margin, bottomMargin=page_margin,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PoRRRegisterTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=15, leading=18, alignment=TA_CENTER,
        textColor=colors.HexColor("#24364B"),
    )
    cell_style = ParagraphStyle(
        "PoRRRegisterCell", parent=styles["BodyText"],
        fontName="Helvetica", fontSize=7, leading=9,
        wordWrap="CJK", spaceAfter=0, spaceBefore=0,
    )
    head_style = ParagraphStyle(
        "PoRRRegisterHead", parent=cell_style, fontName="Helvetica-Bold",
        textColor=colors.white, alignment=TA_CENTER,
    )
    closing_style = ParagraphStyle(
        "PoRRRegisterThankYou", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=10, leading=13,
        alignment=TA_CENTER, textColor=colors.HexColor("#24364B"),
        spaceBefore=5 * mm, spaceAfter=2 * mm,
    )

    from xml.sax.saxutils import escape as xml_escape
    # SEC-19: user text must be escaped before it goes into ReportLab markup.
    generated_by = xml_escape(request.user.get_full_name() or request.user.get_username())
    generation_date = timezone.localdate().strftime("%d %b %Y")
    story = [
        Paragraph(f"<b>Report Generation Date:</b> {generation_date}", styles["Normal"]),
        Paragraph(f"<b>Generated By:</b> {generated_by}", styles["Normal"]),
        Spacer(1, 4 * mm),
        Paragraph("Policy Risk Register – Document Register", title_style),
        Spacer(1, 6 * mm),
    ]

    headers = [
        "SL", "Company", "Department", "Document Name", "Document Category",
        "Approval Date", "Validity Date", "Workflow Status", "Document Status",
    ]
    data = [[Paragraph(h, head_style) for h in headers]]
    for index, (item, dept) in enumerate(rows, 1):
        vals = _register_export_values(item, dept, index)
        row_cells = []
        for column_index, value in enumerate(vals):
            if column_index == 8:
                row_cells.append(DocumentStatusLabel(value))
            else:
                row_cells.append(Paragraph(
                    str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
                    cell_style,
                ))
        data.append(row_cells)

    # Expand the table columns proportionally to the printable page width.
    base_widths = [10, 25, 43, 39, 27, 22, 22, 27, 22]
    base_total = sum(base_widths)
    table_widths = [doc_template.width * value / base_total for value in base_widths]
    table = Table(data, colWidths=table_widths, repeatRows=1, hAlign="LEFT")
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24364B")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D9E0E8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (5, 1), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for row_index, (item, dept) in enumerate(rows, 1):
        if row_index % 2 == 0:
            style_cmds.append((
                "BACKGROUND", (0, row_index), (-1, row_index),
                colors.HexColor("#F6F8FB"),
            ))
    table.setStyle(TableStyle(style_cmds))
    story.extend([table, Spacer(1, 5 * mm), Paragraph("Thank You", closing_style)])

    doc_template.build(story, canvasmaker=NumberedCanvas)
    output.seek(0)
    response = HttpResponse(output.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="PoRR_Document_Register.pdf"'
    return response


@login_required
def document_create(request):
    if request.user.role in ["HOD", "DIVISION_HEAD"]:
        raise PermissionDenied
    if request.method == "POST":
        form = DocumentSubmissionForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            # F9: document, departments, attachments and audit entries are saved
            # together or not at all; files written before a failure are removed.
            stored_files = []
            try:
                with transaction.atomic():
                    document = form.save(commit=False)
                    document.submitted_by = request.user
                    if is_admin(request.user):
                        document.workflow_status = Document.WorkflowStatus.APPROVED
                        document.reviewed_by = request.user
                        document.reviewed_at = timezone.now()
                    else:
                        document.workflow_status = Document.WorkflowStatus.PENDING
                    document.save()
                    document.departments.add(*form.cleaned_data["departments"])
                    created = []
                    for uploaded in form.cleaned_data["attachments"]:
                        attachment = store_attachment(document, uploaded)
                        stored_files.append(attachment.file.name)
                        created.append(attachment)
                    record(
                        request, AuditEvent.Action.DOCUMENT_CREATE, document,
                        changes=diff({}, snapshot(document, AUDITED_DOCUMENT_FIELDS)),
                        description=("Created and auto-approved by PoRR Desk" if is_admin(request.user)
                                     else "Submitted for approval"),
                    )
                    _record_uploads(request, document, created)
            except Exception:
                _delete_stored_files(stored_files)
                raise
            messages.success(request, "Document added successfully." if is_admin(request.user)
                             else "Document submitted and sent to Admin for review.")
            return redirect("document_list")
    else:
        form = DocumentSubmissionForm(user=request.user)
    return render(request, "documents/document_form.html", {"form": form, "page_title": "Add New Document"})


@login_required
def document_edit(request, pk):
    document = get_object_or_404(Document, pk=pk, is_deleted=False)
    if document.is_discontinued:
        messages.error(request, "Discontinued documents cannot be edited. Reinstate the document first.")
        return redirect("document_list")
    was_approved = document.workflow_status == Document.WorkflowStatus.APPROVED
    # Taken before the form is bound: ModelForm validation writes new values onto the instance.
    audit_before = snapshot(document, AUDITED_DOCUMENT_FIELDS)
    if is_admin(request.user):
        editable = document.workflow_status in [Document.WorkflowStatus.APPROVED, Document.WorkflowStatus.REJECTED, Document.WorkflowStatus.PENDING]
    else:
        editable = document.submitted_by_id == request.user.id and document.workflow_status in [
            Document.WorkflowStatus.PENDING, Document.WorkflowStatus.REJECTED
        ]
    if not editable or request.user.role in ["HOD", "DIVISION_HEAD"]:
        raise PermissionDenied
    if request.method == "POST":
        form = DocumentSubmissionForm(request.POST, request.FILES, user=request.user, instance=document)
        if form.is_valid():
            # F9: all changes are saved together or not at all.
            stored_files = []
            try:
                with transaction.atomic():
                    updated = form.save(commit=False)
                    # Any change to an approved document must be re-approved, so the
                    # register never shows content as "approved" that nobody reviewed.
                    # Submitter edits (pending/rejected) are always resubmitted.
                    if not is_admin(request.user) or was_approved:
                        updated.workflow_status = Document.WorkflowStatus.PENDING
                        updated.rejection_reason = ""
                        updated.reviewed_by = None
                        updated.reviewed_at = None
                    updated.save()
                    updated.departments.set(form.cleaned_data["departments"])
                    # F10: attachments ticked "Remove" - rows deleted now, files after commit.
                    removed_files = []
                    for attachment in form.attachments_to_remove:
                        record(request, AuditEvent.Action.ATTACHMENT_REMOVE, attachment,
                               description=f"{attachment.original_name} from document #{updated.pk}")
                        removed_files.append(attachment.file.name)
                        attachment.delete()
                    transaction.on_commit(lambda names=tuple(removed_files): _delete_stored_files(names))
                    created = []
                    for uploaded in form.cleaned_data.get("attachments", []):
                        attachment = store_attachment(updated, uploaded)
                        stored_files.append(attachment.file.name)
                        created.append(attachment)
                    record(
                        request, AuditEvent.Action.DOCUMENT_EDIT, updated,
                        changes=diff(audit_before, snapshot(updated, AUDITED_DOCUMENT_FIELDS)),
                        description=("Approved document edited by PoRR Desk; sent back for re-approval"
                                     if is_admin(request.user) and was_approved else ""),
                    )
                    _record_uploads(request, updated, created)
            except Exception:
                _delete_stored_files(stored_files)
                raise
            if is_admin(request.user) and was_approved:
                messages.warning(
                    request,
                    "Document updated. Because it was already approved, it has been sent back "
                    "to the Approval Queue and must be re-approved.",
                )
            else:
                messages.success(request, "Document updated successfully.")
            return redirect("document_list")
    else:
        form = DocumentSubmissionForm(user=request.user, instance=document)
        form.fields["attachments"].required = False
    return render(request, "documents/document_form.html", {"form": form, "page_title": "Edit Document", "document": document})


@login_required
def approval_queue(request):
    if not is_admin(request.user):
        raise PermissionDenied
    documents = Document.objects.filter(
        workflow_status=Document.WorkflowStatus.PENDING,
        is_deleted=False,
        is_discontinued=False,
    ).select_related("company", "submitted_by").prefetch_related("departments", "attachments")
    page_obj, page_query = paginate(request, documents)
    return render(request, "documents/approval_queue.html", {
        "documents": page_obj.object_list, "page_obj": page_obj, "page_query": page_query,
    })


@login_required
def rejected_documents(request):
    """Show rejected submissions separately to PoRR Desk and Super Admin."""
    if not is_admin(request.user):
        raise PermissionDenied
    documents = Document.objects.filter(
        workflow_status=Document.WorkflowStatus.REJECTED,
        is_deleted=False,
        is_discontinued=False,
    ).select_related("company", "submitted_by", "reviewed_by").prefetch_related(
        "departments", "attachments"
    ).order_by("-reviewed_at", "-submitted_at")
    page_obj, page_query = paginate(request, documents)
    return render(request, "documents/rejected_documents.html", {
        "documents": page_obj.object_list, "page_obj": page_obj, "page_query": page_query,
    })


def _review_version(document):
    """Fingerprint of the document as the reviewer saw it (changes on every save)."""
    return document.updated_at.isoformat() if document.updated_at else ""


def _review_block_reason(document):
    """Return why a document cannot be approved/rejected now, or None if it can."""
    if document.is_discontinued:
        return "Discontinued documents cannot be approved or rejected. Reinstate it first."
    if document.workflow_status != Document.WorkflowStatus.PENDING:
        return (
            f"Only documents pending approval can be approved or rejected. "
            f"This document is currently {document.get_workflow_status_display()}."
        )
    return None


def _apply_review_decision(request, pk, **changes):
    """
    Approve/reject only if the document is still PENDING, not discontinued, and
    unchanged since the reviewer opened it (optimistic lock on updated_at).
    Returns (document, error_message).
    """
    document = get_object_or_404(Document, pk=pk, is_deleted=False)
    reason = _review_block_reason(document)
    if reason:
        return document, reason
    if request.POST.get("review_version", "") != _review_version(document):
        return document, (
            "This document was changed after you opened it. "
            "Please review the latest version before deciding."
        )
    now = timezone.now()
    updated = Document.objects.filter(
        pk=pk,
        is_deleted=False,
        is_discontinued=False,
        workflow_status=Document.WorkflowStatus.PENDING,
        updated_at=document.updated_at,
    ).update(reviewed_by=request.user, reviewed_at=now, updated_at=now, **changes)
    if not updated:
        return document, (
            "This document was changed by someone else while you were reviewing it. "
            "Please review the latest version before deciding."
        )
    return document, None


@login_required
def document_review(request, pk):
    if not is_admin(request.user):
        raise PermissionDenied
    document = get_object_or_404(Document, pk=pk, is_deleted=False)
    return render(request, "documents/document_review.html", {
        "document": document,
        "review_version": _review_version(document),
        "review_block_reason": _review_block_reason(document),
    })


@login_required
@require_POST
def document_approve(request, pk):
    if not is_admin(request.user):
        raise PermissionDenied
    document, error = _apply_review_decision(
        request, pk,
        workflow_status=Document.WorkflowStatus.APPROVED,
        rejection_reason="",
    )
    if error:
        messages.error(request, error)
        return redirect("document_review", pk=pk)
    record(request, AuditEvent.Action.DOCUMENT_APPROVE, document,
           changes={"workflow_status": {"before": "PENDING", "after": "APPROVED"}})
    messages.success(request, "Document approved and added to the approved register.")
    return redirect("approval_queue")


@login_required
@require_POST
def document_reject(request, pk):
    if not is_admin(request.user):
        raise PermissionDenied
    reason = request.POST.get("rejection_reason", "").strip()
    if not reason:
        messages.error(request, "A rejection reason is mandatory.")
        return redirect("document_review", pk=pk)
    document, error = _apply_review_decision(
        request, pk,
        workflow_status=Document.WorkflowStatus.REJECTED,
        rejection_reason=reason,
    )
    if error:
        messages.error(request, error)
        return redirect("document_review", pk=pk)
    record(request, AuditEvent.Action.DOCUMENT_REJECT, document,
           changes={"workflow_status": {"before": "PENDING", "after": "REJECTED"}},
           description=f"Reason: {reason}")
    messages.success(request, "Document rejected. The submitter can edit and resubmit it.")
    return redirect("approval_queue")


@login_required
def attachment_download(request, pk):
    """Save the PDF to disk (Content-Disposition: attachment)."""
    return _serve_attachment(request, pk, inline=False)


@login_required
def attachment_view(request, pk):
    """Open the PDF in the browser's PDF reader (new tab) - it can be downloaded from there."""
    return _serve_attachment(request, pk, inline=True)


def _serve_attachment(request, pk, *, inline):
    """Shared permission checks, decryption and audit for viewing and downloading a PDF."""
    attachment = get_object_or_404(DocumentAttachment.objects.select_related("document"), pk=pk)
    document = attachment.document
    if document.is_deleted:
        raise Http404
    if request.user.role == "UORM":
        # Discontinued documents are withdrawn from use: hide their files from users.
        if document.is_discontinued:
            raise Http404
        if not document.departments.filter(pk=request.user.department_id).exists():
            raise PermissionDenied
        if document.workflow_status != Document.WorkflowStatus.APPROVED and document.submitted_by_id != request.user.id:
            raise PermissionDenied
    elif not is_admin(request.user):
        # Explicit allow-list: only UORM (checked above), PoRR Desk and Super Admin
        # may download. Team ERM, BORG/SORG and any unknown role are refused.
        raise PermissionDenied
    if attachment.is_encrypted:
        try:
            content = read_attachment(attachment)
        except ImproperlyConfigured:
            security_logger.error("Attachment %s is encrypted but no decryption key is configured.", attachment.pk)
            raise PermissionDenied("Attachment decryption key is not configured.")
        except InvalidToken:
            security_logger.error("Attachment %s could not be decrypted with the configured key(s).", attachment.pk)
            raise Http404("Attachment could not be decrypted.")
        source = BytesIO(content)
    else:
        source = attachment.file.open("rb")  # FileResponse closes it when the response finishes
    record(request,
           AuditEvent.Action.ATTACHMENT_VIEW if inline else AuditEvent.Action.ATTACHMENT_DOWNLOAD,
           attachment, description=f"{attachment.original_name} from document #{document.pk}")
    # Django builds a safe Content-Disposition header (RFC 6266 filename* for non-English
    # names): "inline" lets the browser display the PDF, "attachment" forces a download.
    # The filename is kept for inline too, so "Download" in the PDF reader uses it.
    response = FileResponse(
        source, content_type="application/pdf", as_attachment=not inline, filename=attachment.original_name
    )
    response["X-Content-Type-Options"] = "nosniff"
    # Confidential documents: never keep a copy in browser or proxy caches.
    response["Cache-Control"] = "private, no-store, max-age=0"
    return response


@login_required
def discontinue_list(request):
    if not is_admin(request.user):
        raise PermissionDenied
    documents = Document.objects.filter(
        is_deleted=False, is_discontinued=True
    ).select_related("company", "submitted_by", "discontinued_by").prefetch_related("departments")
    page_obj, page_query = paginate(request, documents)
    return render(request, "documents/discontinue_list.html", {
        "documents": page_obj.object_list, "page_obj": page_obj, "page_query": page_query,
    })


@login_required
@require_POST
def toggle_discontinue(request, pk):
    if not is_admin(request.user):
        raise PermissionDenied
    document = get_object_or_404(Document, pk=pk, is_deleted=False)
    if document.is_discontinued:
        document.is_discontinued = False
        document.discontinued_at = None
        document.discontinued_by = None
        messages.success(request, "Document has been marked as continued and restored to the active register.")
    else:
        document.is_discontinued = True
        document.discontinued_at = timezone.now()
        document.discontinued_by = request.user
        messages.success(request, "Document discontinued. It is now hidden from all user and HoD dashboards.")
    document.save(update_fields=["is_discontinued", "discontinued_at", "discontinued_by", "updated_at"])
    # The audit trail keeps who discontinued it even after it is reinstated.
    record(request,
           AuditEvent.Action.DOCUMENT_DISCONTINUE if document.is_discontinued else AuditEvent.Action.DOCUMENT_REINSTATE,
           document,
           changes={"is_discontinued": {"before": not document.is_discontinued, "after": document.is_discontinued}})
    return redirect("discontinue_list" if document.is_discontinued else "document_list")
