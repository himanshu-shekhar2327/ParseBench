"""Small file builders shared by the backend tests."""

import io
from pathlib import Path

from PIL import Image
from reportlab.pdfgen import canvas


def make_pdf(path: Path, sizes: list[tuple[float, float]]) -> Path:
    """Write a PDF with one page per (width, height) in points."""
    pdf = canvas.Canvas(str(path), pagesize=sizes[0])
    for index, size in enumerate(sizes):
        pdf.setPageSize(size)
        pdf.drawString(72, size[1] - 72, f"Page {index + 1}")
        pdf.showPage()
    pdf.save()
    return path


def pdf_bytes(sizes: list[tuple[float, float]]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=sizes[0])
    for size in sizes:
        pdf.setPageSize(size)
        pdf.drawString(72, size[1] - 72, "Invoice")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_png(path: Path, width: int, height: int) -> Path:
    Image.new("RGB", (width, height), "white").save(path)
    return path
