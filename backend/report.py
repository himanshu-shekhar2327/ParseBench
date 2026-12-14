"""A one-page PDF report of the recommendation for one document, to share
with a team: the verdict and its reasons, every parser's numbers, and page 1
with the recommended parser's blocks coloured by agreement."""

from __future__ import annotations

import io
import os
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as PdfImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.costs import money

# reportlab's bundled Vera fonts have "≈", which the built-in Helvetica lacks.
FONT, BOLD = "ParseBenchSans", "ParseBenchSans-Bold"
MARGIN = 40
IMAGE_MAX_HEIGHT = 380
STATUS_LABELS = {"success": "Success", "partial": "Partial", "failed": "Failed", "timeout": "Timed out"}
AGREEMENT_KEY = ("green: same text, amber: partly the same, red: different text or numbers, "
                 "grey: too little text to check")


def _register_fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    import reportlab

    folder = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    pdfmetrics.registerFont(TTFont(FONT, os.path.join(folder, "Vera.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD, os.path.join(folder, "VeraBd.ttf")))


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=FONT, fontSize=9, leading=12, textColor=colors.HexColor("#334155"))
    return {
        "title": ParagraphStyle("title", base, fontName=BOLD, fontSize=16, leading=20,
                                textColor=colors.HexColor("#0f172a")),
        "facts": ParagraphStyle("facts", base, textColor=colors.HexColor("#64748b")),
        "headline": ParagraphStyle("headline", base, fontName=BOLD, fontSize=12, leading=15,
                                   textColor=colors.HexColor("#0f172a")),
        "body": base,
        "small": ParagraphStyle("small", base, fontSize=8, leading=10, textColor=colors.HexColor("#64748b")),
        "cell": ParagraphStyle("cell", base, fontSize=8, leading=10),
        "heading": ParagraphStyle("heading", base, fontName=BOLD, fontSize=10, leading=13,
                                  textColor=colors.HexColor("#0f172a")),
    }


def _doctype_label(doctype: dict | None, extension: str) -> str | None:
    if not doctype:
        return None
    if extension != ".pdf":
        return "Image (read with OCR)" if doctype["type"] == "scanned" else "Office file"
    pages, scanned = doctype["pages"], doctype["scanned_pages"]
    if doctype["type"] == "scanned":
        return f"Scanned (all {pages} pages)" if pages != 1 else "Scanned"
    if doctype["type"] == "mixed":
        return f"Mixed: {scanned} of {pages} pages scanned"
    return "Digital (text layer on every page)"


def _money(value: float | None, digits: int) -> str:
    if value is None:
        return "—"
    if value == 0:
        return "Free"
    return f"≈${value:.{digits}f}" if digits == 4 else f"≈{money(value)}"


def _cells(row: dict) -> list[str]:
    time = "—" if row["latency_seconds"] is None else f"{row['latency_seconds']:.1f} s"
    if row["cold_start"] and row["latency_seconds"] is not None:
        time += " (first run)"
    return [
        row["parser_name"],
        STATUS_LABELS.get(row["status"], row["status"]),
        time,
        _money(row["cost_per_page"], 4),
        _money(row["cost_document"], 2),
        "—" if row["table_count"] is None else str(row["table_count"]),
        "—" if row["agreement"] is None else f"{int(row['agreement'] * 100 + 0.5)}%",
        "—" if row["low_confidence"] is None else str(row["low_confidence"]),
    ]


def _verdict_box(rec: dict, styles: dict, width: float) -> Table:
    verdict = rec["verdict"]
    parts = [Paragraph(escape(verdict["headline"]), styles["headline"])]
    parts += [Paragraph(f"• {escape(reason)}", styles["body"]) for reason in verdict["reasons"]]
    if verdict["alternative"]:
        parts.append(Paragraph(escape(verdict["alternative"]), styles["body"]))
    parts.append(Spacer(1, 4))
    parts += [Paragraph(escape(caveat), styles["small"]) for caveat in rec["caveats"]]
    box = Table([[parts]], colWidths=[width])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef2ff")),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#c7d2fe")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return box


def _parser_table(rec: dict, styles: dict, width: float) -> Table:
    header = ["Parser", "Status", "Time", "≈ Cost/page", "≈ Cost here", "Tables", "Agreement", "Low-conf. words"]
    data = [[Paragraph(escape(text), styles["cell"]) for text in header]]
    data += [[Paragraph(escape(text), styles["cell"]) for text in _cells(row)] for row in rec["rows"]]
    fractions = [0.22, 0.1, 0.13, 0.11, 0.11, 0.08, 0.11, 0.14]
    table = Table(data, colWidths=[width * f for f in fractions], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table


def _page_image(image: Image.Image, width: float) -> PdfImage:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85)
    buffer.seek(0)
    scale = min(width / image.width, IMAGE_MAX_HEIGHT / image.height)
    return PdfImage(buffer, width=image.width * scale, height=image.height * scale)


def build_report(recommendation: dict, page_image: Image.Image | None, generated: str) -> bytes:
    """The report as PDF bytes. `page_image` is page 1, already drawn on (or None)."""
    _register_fonts()
    styles = _styles()
    width = A4[0] - 2 * MARGIN
    filename = recommendation["filename"]
    extension = os.path.splitext(filename)[1].lower()

    facts = [extension.lstrip(".").upper() or "File"]
    doctype = recommendation.get("doctype")
    if doctype and doctype.get("pages"):
        facts.append(f"{doctype['pages']} page{'' if doctype['pages'] == 1 else 's'}")
    label = _doctype_label(doctype, extension)
    if label:
        facts.append(label)

    story = [
        Paragraph(escape(filename), styles["title"]),
        Paragraph(escape(" · ".join(facts)), styles["facts"]),
        Spacer(1, 12),
        _verdict_box(recommendation, styles, width),
        Spacer(1, 12),
        Paragraph("How the parsers did", styles["heading"]),
        Spacer(1, 4),
        _parser_table(recommendation, styles, width),
    ]
    if page_image is not None:
        winner = next((row["parser_name"] for row in recommendation["rows"]
                       if row["parser_id"] == recommendation["verdict"]["parser_id"]), None)
        caption = (f"Page 1 with {winner}'s blocks coloured by agreement ({AGREEMENT_KEY})."
                   if winner else "Page 1.")
        story += [Spacer(1, 12), Paragraph(escape(caption), styles["small"]), Spacer(1, 4),
                  _page_image(page_image, width)]

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(FONT, 7)
        canvas.setFillColor(colors.HexColor("#94a3b8"))
        canvas.drawString(MARGIN, MARGIN / 2, f"Generated {generated} by ParseBench")
        canvas.restoreState()

    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                                 topMargin=MARGIN, bottomMargin=MARGIN,
                                 title=f"ParseBench report: {filename}", author="ParseBench")
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
