"""Fraud analytics report: Matplotlib figures embedded in a PDF, plus CSV export."""
import csv
import io
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")  # no display needed
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from django.utils import timezone  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: E402

GREEN, AMBER, RED, GREY = "#2e9e6f", "#d8ae52", "#d6453b", "#8a9a92"


def _png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def chart_risk(s):
    fig, ax = plt.subplots(figsize=(4.2, 3))
    vals = [s["normal"], s["suspicious"], s["high_risk"]]
    bars = ax.bar(["Normal", "Suspicious", "High risk"], vals, color=[GREEN, AMBER, RED])
    ax.bar_label(bars)
    ax.set_title("Transactions by risk level"); ax.set_ylabel("Transactions")
    ax.spines[["top", "right"]].set_visible(False)
    return _png(fig)


def chart_activity(s):
    a = s["activity"]
    fig, ax = plt.subplots(figsize=(7, 3))
    x = np.arange(len(a["labels"]))
    ax.bar(x, a["total"], color="#9fc9b6", label="All transactions")
    ax.bar(x, a["flagged"], color=RED, label="Flagged")
    step = max(1, len(x) // 8)
    ax.set_xticks(x[::step]); ax.set_xticklabels(a["labels"][::step], rotation=0, fontsize=8)
    ax.set_title("Daily activity"); ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    return _png(fig)


def chart_amounts(s):
    b = s["amount_bins"]
    fig, ax = plt.subplots(figsize=(7, 3))
    if b["counts"]:
        ax.bar(range(len(b["counts"])), b["counts"], color="#7fb5a0")
        ax.set_xticks(range(len(b["counts"]))); ax.set_xticklabels(b["labels"], rotation=35, ha="right", fontsize=7)
    ax.set_title("How transaction amounts are spread (log-spaced bands)"); ax.set_ylabel("Transactions")
    ax.spines[["top", "right"]].set_visible(False)
    return _png(fig)


def build_pdf(s, owner_name, alerts_open, currency_note=""):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm, title="SalamaNet AI fraud analytics report", author="SalamaNet AI")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=20, textColor=colors.HexColor("#0f7a55"), alignment=0)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, spaceBefore=10)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, textColor=colors.HexColor("#555555"))
    story = [Paragraph("SalamaNet AI: fraud analytics report", h1),
             Paragraph(f"Prepared for {escape(owner_name)} on {timezone.localtime():%d %b %Y, %H:%M}", small), HRFlowable(width="100%", color=colors.HexColor("#0f7a55"), spaceBefore=4, spaceAfter=8)]
    kpi = [["Transactions", "Analysed", "Normal", "Suspicious", "High risk"],
           [s["total"], s["analysed"], s["normal"], s["suspicious"], s["high_risk"]]]
    t = Table(kpi, colWidths=[34 * mm] * 5)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f3ee")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6cf")), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, 1), 14)]))
    story += [t, Spacer(1, 6)]
    if s["value_by_currency"]:
        vals = ", ".join(f"{v['currency']} {v['value']:,.2f}" for v in s["value_by_currency"])
        fl = ", ".join(f"{v['currency']} {v['value']:,.2f}" for v in s["flagged_value_by_currency"]) or "none"
        story += [Paragraph(f"<b>Total value:</b> {escape(vals)}<br/><b>Value of flagged transactions:</b> {escape(fl)}<br/><b>Open fraud alerts:</b> {alerts_open}", body)]
    story += [Paragraph("What this shows", h2)] + [Paragraph("• " + escape(i), body) for i in s["insights"]]
    if s["total"]:
        story += [Paragraph("Charts", h2), Image(io.BytesIO(chart_risk(s)), width=95 * mm, height=68 * mm), Image(io.BytesIO(chart_activity(s)), width=165 * mm, height=71 * mm),
                  Image(io.BytesIO(chart_amounts(s)), width=165 * mm, height=71 * mm)]
    if s["rules"]:
        story += [Paragraph("Warning signs that triggered most often", h2), Table([["Warning sign", "Times"]] + [[r["label"], r["count"]] for r in s["rules"]], colWidths=[130 * mm, 30 * mm],
                  style=TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6cf")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f3ee"))]))]
    story += [Spacer(1, 10), HRFlowable(width="100%", color=colors.HexColor("#c9d6cf")), Paragraph(
        "This report is produced by transparent rules, not machine learning. A risk score is a tally of rule points, not the probability of fraud. "
        "A flagged transaction is unusual and should be reviewed; it is not proof of fraud. " + escape(currency_note), small)]
    doc.build(story)
    return buf.getvalue()


def _safe(v):
    t = "" if v is None else str(v)
    return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t


def build_csv(qs):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["reference", "account", "amount", "currency", "type", "timestamp", "status", "counterparty", "location", "channel", "risk_level", "risk_score", "why_flagged"])
    for t in qs.iterator():
        why = " | ".join(f"{r['title']}: {r['detail']}" for r in (t.explanations or []))
        w.writerow([_safe(x) for x in [t.reference, t.account_id, t.amount, t.currency, t.tx_type, t.timestamp.isoformat(), t.status, t.counterparty, t.location, t.channel, t.risk_level, t.risk_score, why]])
    return out.getvalue()
