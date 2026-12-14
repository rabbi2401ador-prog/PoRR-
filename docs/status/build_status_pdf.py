"""Build docs/status/PoRR_Status_Report.pdf from docs/status/status_data.py.

    .venv\\Scripts\\python.exe docs\\status\\build_status_pdf.py

Uses ReportLab (already a project dependency). Edit status_data.py, never this file,
to change the content.
"""
import importlib.util
from collections import Counter
from pathlib import Path

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "PoRR_Status_Report.pdf"

spec = importlib.util.spec_from_file_location("status_data", HERE / "status_data.py")
data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data)

RED = colors.HexColor("#D71920")
NAVY = colors.HexColor("#26354D")
INK = colors.HexColor("#202938")
MUTED = colors.HexColor("#697586")
LINE = colors.HexColor("#E3E8F0")
SOFT = colors.HexColor("#F5F7FB")
STATUS_COLORS = {
    "FIXED": (colors.HexColor("#E6F4EA"), colors.HexColor("#1E7B34")),
    "DONE": (colors.HexColor("#E6F4EA"), colors.HexColor("#1E7B34")),
    "PARTIAL": (colors.HexColor("#FFF4E0"), colors.HexColor("#9A6200")),
    "DECISION": (colors.HexColor("#EAF0FB"), colors.HexColor("#2A4F9C")),
    "IT": (colors.HexColor("#EAF0FB"), colors.HexColor("#2A4F9C")),
    "OPEN": (colors.HexColor("#FDECEC"), colors.HexColor("#B3261E")),
}
SEVERITY_COLORS = {"High": RED, "Medium": colors.HexColor("#C77700"), "Low": colors.HexColor("#4A6FA5"),
                   "Info": MUTED}

PAGE = landscape(A4)
MARGIN = 14 * mm
WIDTH = PAGE[0] - 2 * MARGIN

base = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=26, leading=31,
                            textColor=NAVY, alignment=TA_LEFT, spaceAfter=4),
    "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontSize=12, leading=16, textColor=MUTED),
    "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=16, leading=20,
                         textColor=NAVY, spaceBefore=2, spaceAfter=6),
    "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=15,
                         textColor=RED, spaceBefore=8, spaceAfter=4),
    "body": ParagraphStyle("body", parent=base["Normal"], fontSize=9.5, leading=13, textColor=INK),
    "small": ParagraphStyle("small", parent=base["Normal"], fontSize=8, leading=10.5, textColor=INK),
    "muted": ParagraphStyle("muted", parent=base["Normal"], fontSize=8, leading=10.5, textColor=MUTED),
    "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=7.6, leading=9.6, textColor=INK),
    "cellb": ParagraphStyle("cellb", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.6, leading=9.6,
                            textColor=INK),
    "head": ParagraphStyle("head", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.8, leading=9.6,
                           textColor=colors.white),
    "kpi_label": ParagraphStyle("kpi_label", parent=base["Normal"], fontSize=8.5, leading=11, textColor=MUTED,
                                alignment=TA_CENTER),
    "kpi_now": ParagraphStyle("kpi_now", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=17, leading=21,
                              textColor=NAVY, alignment=TA_CENTER),
    "kpi_before": ParagraphStyle("kpi_before", parent=base["Normal"], fontSize=8.5, leading=11, textColor=RED,
                                 alignment=TA_CENTER),
}


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def P(text, style="cell"):
    return Paragraph(esc(text), S[style])


def grid(rows, col_widths, header_bg=NAVY, zebra=True, extra=None):
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    if zebra:
        for r in range(2, len(rows), 2):
            style.append(("BACKGROUND", (0, r), (-1, r), SOFT))
    table.setStyle(TableStyle(style + (extra or [])))
    return table


def status_cell_styles(rows, col):
    """Colour the status column per row."""
    styles = []
    for r, row in enumerate(rows[1:], start=1):
        key = getattr(row[col], "status_key", None)
        if key in STATUS_COLORS:
            bg, fg = STATUS_COLORS[key]
            styles.append(("BACKGROUND", (col, r), (col, r), bg))
    return styles


def status_para(status):
    bg, fg = STATUS_COLORS.get(status, (SOFT, INK))
    p = Paragraph(f'<font color="{fg.hexval()}"><b>{esc(status)}</b></font>', S["cell"])
    p.status_key = status
    return p


class NumberedCanvas(rl_canvas.Canvas):
    """Adds header line and 'Page x of y' footer to every page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._decorate(total)
            super().showPage()
        super().save()

    def _decorate(self, total):
        w, h = PAGE
        self.setFillColor(RED)
        self.rect(0, h - 6, w, 6, stroke=0, fill=1)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        rev, rdate, _ = data.REVISIONS[0]
        self.drawString(MARGIN, 8 * mm, f"{data.PROJECT}  |  Status report rev {rev} ({rdate})  |  Internal use - IDLC")
        self.drawRightString(w - MARGIN, 8 * mm, f"Page {self._pageNumber} of {total}")


def kpi_cards():
    cells = []
    for label, before, now in data.KPIS:
        cells.append([P(now, "kpi_now"), P(label, "kpi_label"), P(f"before: {before}", "kpi_before")])
    cards = [Table([[c[0]], [c[1]], [c[2]]], colWidths=[WIDTH / 3 - 8]) for c in cells]
    for card in cards:
        card.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
    rows = [cards[i:i + 3] for i in range(0, len(cards), 3)]
    outer = Table(rows, colWidths=[WIDTH / 3] * 3)
    outer.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return outer


def throughput_chart():
    users = [str(step[0]) for step in data.LOAD_STEPS]
    drawing = Drawing(WIDTH * 0.48, 165)
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 40, 30, WIDTH * 0.48 - 70, 110
    chart.data = [[s[1] for s in data.LOAD_STEPS], [s[4] for s in data.LOAD_STEPS]]
    chart.categoryAxis.categoryNames = [f"{u} users" for u in users]
    chart.categoryAxis.labels.fontSize = 7.5
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(max(chart.data[0]), max(chart.data[1])) * 1.2
    chart.valueAxis.labels.fontSize = 7.5
    chart.bars[0].fillColor = colors.HexColor("#C9CFD9")
    chart.bars[1].fillColor = RED
    chart.barSpacing = 2
    chart.groupSpacing = 10
    drawing.add(chart)
    drawing.add(String(40, 150, "Requests per second (higher is better)", fontName="Helvetica-Bold", fontSize=8.5,
                       fillColor=NAVY))
    legend = Legend()
    legend.x, legend.y = WIDTH * 0.48 - 130, 158
    legend.fontSize = 7.5
    legend.colorNamePairs = [(colors.HexColor("#C9CFD9"), "Before"), (RED, "After fixes")]
    legend.alignment = "right"
    legend.columnMaximum = 1
    legend.deltax = 60
    drawing.add(legend)
    return drawing


def build():
    doc = SimpleDocTemplate(str(OUTPUT), pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN + 2 * mm, bottomMargin=MARGIN + 2 * mm,
                            title=data.REPORT_TITLE, author="PoRR remediation", subject=data.PROJECT)
    story = []
    rev, rdate, rnote = data.REVISIONS[0]
    statuses = Counter(f[5] for f in data.FINDINGS)

    # ---- cover
    story += [
        Spacer(1, 6 * mm),
        Paragraph(esc(data.REPORT_TITLE), S["title"]),
        Paragraph(f"{esc(data.PROJECT)}  |  Revision {esc(rev)}  |  {esc(rdate)}", S["subtitle"]),
        Paragraph(f"Prepared for: {esc(data.PREPARED_FOR)}", S["subtitle"]),
        Spacer(1, 6 * mm),
        kpi_cards(),
        Spacer(1, 5 * mm),
        Paragraph("Summary", S["h2"]),
        Paragraph(
            f"An in-depth security, performance and load assessment of PoRR found {len(data.FINDINGS)} issues "
            f"(4 High, none Critical) and showed the application slowing to over 20 seconds per page under load. "
            f"All remediation phases are complete: <b>{statuses['FIXED']} findings fixed</b>, "
            f"{statuses['PARTIAL']} partly fixed, and {statuses['DECISION']} waiting for an owner decision. "
            f"Every fix was verified by automated tests, by re-running the original attacks, and, for performance "
            f"changes, by comparing page output before and after. The remaining items need IDLC IT "
            f"(certificate, servers, SMTP, SSO, external test) or owner decisions; see the last section.",
            S["body"]),
        Spacer(1, 3 * mm),
        Paragraph(f"<b>This revision:</b> {esc(rnote)}", S["muted"]),
        PageBreak(),
    ]

    # ---- phases
    rows = [[P(h, "head") for h in ("Phase", "Scope", "Items", "Status", "Completed")]]
    for phase, scope, items, status, date in data.PHASES:
        rows.append([P(phase, "cellb"), P(scope), P(items), status_para(status), P(date)])
    story += [Paragraph("1. Remediation phases", S["h1"]),
              grid(rows, [25 * mm, WIDTH - 115 * mm, 30 * mm, 28 * mm, 32 * mm],
                   extra=status_cell_styles(rows, 3)),
              Spacer(1, 5 * mm)]

    # ---- findings
    rows = [[P(h, "head") for h in ("ID", "Finding", "Severity", "Before", "After (what changed)", "Status",
                                    "Verified by")]]
    sev_styles = []
    for i, (fid, title, sev, before, after, status, verified) in enumerate(data.FINDINGS, start=1):
        sev_color = SEVERITY_COLORS.get(sev, INK)
        rows.append([P(fid, "cellb"), P(title, "cellb"),
                     Paragraph(f'<font color="{sev_color.hexval()}"><b>{esc(sev)}</b></font>', S["cell"]),
                     P(before), P(after), status_para(status), P(verified)])
    story += [Paragraph("2. Security findings - before and after", S["h1"]),
              Paragraph("FIXED = done and verified; PARTIAL = code done, a remaining step belongs to the owner/IT; "
                        "DECISION = needs an owner decision.", S["muted"]),
              Spacer(1, 2 * mm),
              grid(rows, [15 * mm, 42 * mm, 16 * mm, 55 * mm, 70 * mm, 19 * mm, WIDTH - 217 * mm],
                   extra=status_cell_styles(rows, 5)),
              PageBreak()]

    # ---- attacks
    rows = [[P(h, "head") for h in ("Live attack test (on an isolated copy)", "Before", "After")]]
    extra = []
    for test, before, after in data.ATTACKS:
        before_cell = (Paragraph(f'<font color="{RED.hexval()}"><b>{esc(before)}</b></font>', S["cell"])
                       if before.startswith("Vulnerable") else P(before))
        rows.append([P(test, "cellb"), before_cell, P(after)])
    story += [Paragraph("3. Live attack tests - before and after", S["h1"]),
              grid(rows, [WIDTH * 0.5, WIDTH * 0.2, WIDTH * 0.3], extra=extra),
              Spacer(1, 6 * mm)]

    # ---- performance
    rows = [[P(h, "head") for h in ("Page (5,000 documents)", "Before", "After")]]
    for page, before, after in data.PAGE_TIMINGS:
        rows.append([P(page, "cellb"), P(before), P(after)])
    timing_table = grid(rows, [WIDTH * 0.2, WIDTH * 0.13, WIDTH * 0.13])
    rows = [[P(h, "head") for h in ("Users", "Before req/s", "Before median", "Before p95",
                                    "After req/s", "After median", "After p95")]]
    for u, br, bm, bp, ar, am, ap in data.LOAD_STEPS:
        rows.append([P(str(u), "cellb"), P(f"{br}"), P(f"{bm:,} ms"), P(f"{bp:,} ms"),
                     P(f"{ar}", "cellb"), P(f"{am:,} ms", "cellb"), P(f"{ap:,} ms", "cellb")])
    load_table = grid(rows, [WIDTH * 0.46 / 7] * 7)
    side = Table([[timing_table], [Spacer(1, 4 * mm)], [load_table]], colWidths=[WIDTH * 0.48])
    side.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    layout = Table([[side, throughput_chart()]], colWidths=[WIDTH * 0.5, WIDTH * 0.5])
    layout.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [KeepTogether([Paragraph("4. Performance and load - before and after", S["h1"]), layout,
                            Spacer(1, 2 * mm), Paragraph(esc(data.LOAD_NOTE), S["muted"])]),
              PageBreak()]

    # ---- features
    rows = [[P(h, "head") for h in ("New capability", "What it gives")]]
    for name, what in data.FEATURES:
        rows.append([P(name, "cellb"), P(what)])
    story += [Paragraph("5. New capabilities developed", S["h1"]),
              grid(rows, [WIDTH * 0.25, WIDTH * 0.75]), Spacer(1, 6 * mm)]

    # ---- open items
    rows = [[P(h, "head") for h in ("Still open", "Why", "Who")]]
    for item, why, who in data.OPEN_ITEMS:
        rows.append([P(item, "cellb"), P(why), P(who)])
    story += [KeepTogether([Paragraph("6. Still open (not code - owner or IDLC IT)", S["h1"]),
                            grid(rows, [WIDTH * 0.42, WIDTH * 0.43, WIDTH * 0.15])]),
              Spacer(1, 6 * mm)]

    # ---- revisions
    rows = [[P(h, "head") for h in ("Revision", "Date", "What changed")]]
    for r, d, note in data.REVISIONS:
        rows.append([P(r, "cellb"), P(d), P(note)])
    story += [KeepTogether([Paragraph("7. Revision history", S["h1"]),
                            grid(rows, [20 * mm, 25 * mm, WIDTH - 45 * mm])])]

    doc.build(story, canvasmaker=NumberedCanvas)
    return OUTPUT


if __name__ == "__main__":
    path = build()
    print(f"Wrote {path}")
