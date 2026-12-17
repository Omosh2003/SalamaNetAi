"""PDF and CSV report builders."""
import csv
from io import BytesIO, StringIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

EMERALD = colors.HexColor("#0f7a55")
INK = colors.HexColor("#0b1f17")
LEVEL_COLORS = {"critical": "#c0392b", "high": "#d2691e", "medium": "#b8860b", "low": "#2e7d6b", "none": "#2e9e6f", "unknown": "#6b7a73"}


def build_pdf(title, obj, facts, findings, recommendations, disclaimer):
    buff = BytesIO()
    doc = SimpleDocTemplate(buff, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=title, author="SalamaNet AI")
    ss = getSampleStyleSheet()
    h_brand = ParagraphStyle("brand", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=20, textColor=EMERALD, alignment=0, spaceAfter=2)
    h_title = ParagraphStyle("t", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=14, textColor=INK, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=11, textColor=INK, spaceBefore=12, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, textColor=colors.HexColor("#555555"), leading=11)
    mono = ParagraphStyle("m", parent=body, fontName="Courier", fontSize=8.5, leading=11)

    level = obj.risk_level
    badge = Table([[Paragraph(f'<font color="white"><b>{escape(obj.risk_label)}</b></font>', body),
                    Paragraph(f"Rule score: <b>{obj.score}/100</b> (a rule tally, not a probability)", body)]],
                  colWidths=[48 * mm, 122 * mm])
    badge.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), colors.HexColor(LEVEL_COLORS[level])),
                               ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#c9d6cf")),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story = [Paragraph("SalamaNet AI", h_brand), Paragraph(escape(title), h_title),
             Paragraph(f"Generated {timezone.localtime().strftime('%d %b %Y, %H:%M')} (Africa/Nairobi)", small),
             HRFlowable(width="100%", color=EMERALD, thickness=1.2, spaceBefore=6, spaceAfter=10), badge, Spacer(1, 8)]
    rows = [[Paragraph(f"<b>{escape(k)}</b>", body), Paragraph(escape(str(v)), mono if k == "SHA-256" else body)] for k, v in facts]
    facts_tbl = Table(rows, colWidths=[38 * mm, 132 * mm])
    facts_tbl.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d5dfd9")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [facts_tbl, Paragraph("Detection findings", h2)]
    story.append(ListFlowable([ListItem(Paragraph(escape(f), body)) for f in findings] or [ListItem(Paragraph("None recorded.", body))],
                              bulletType="bullet", leftIndent=12))
    story.append(Paragraph("Recommended actions", h2))
    story.append(ListFlowable([ListItem(Paragraph(escape(r), body)) for r in recommendations], bulletType="bullet", leftIndent=12))
    story += [Spacer(1, 14), HRFlowable(width="100%", color=colors.HexColor("#c9d6cf"), thickness=0.5), Spacer(1, 4), Paragraph(escape(disclaimer), small)]
    doc.build(story)
    return buff.getvalue()


def _safe_cell(value):
    """Neutralise spreadsheet formula injection in CSV exports."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def build_csv(header, rows):
    out = StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for r in rows:
        w.writerow([_safe_cell(c) for c in r])
    return out.getvalue()
