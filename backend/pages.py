"""Render a document's pages to JPEG data URLs for the bounding-box viewer.

PDFs are rendered with pypdfium2 and images are opened with Pillow (both are
already installed as Docling dependencies). Office formats have no page
geometry to draw on, so they are rejected.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Iterator
from pathlib import Path

from PIL import Image

PAGEABLE_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
UNSUPPORTED_MESSAGE = "Bounding boxes need a PDF or image."


class UnsupportedPagesFormat(ValueError):
    """Raised for file types that have no pages to render (DOCX, XLSX, PPTX…)."""


def _data_url(image: Image.Image, jpeg_quality: int) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=jpeg_quality)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _page_entry(number: int, image: Image.Image, jpeg_quality: int) -> dict:
    return {
        "page": number,
        "width_px": image.width,
        "height_px": image.height,
        "image": _data_url(image, jpeg_quality),
    }


def _pageable_extension(path: Path) -> str:
    extension = path.suffix.lower()
    if extension not in PAGEABLE_EXTENSIONS:
        raise UnsupportedPagesFormat(UNSUPPORTED_MESSAGE)
    return extension


def count_pages(path: Path) -> int:
    """How many pages a PDF has (an image is one page)."""
    path = Path(path)
    if _pageable_extension(path) != ".pdf":
        return 1
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def iter_page_images(path: Path, max_pages: int, long_side_px: int) -> Iterator[Image.Image]:
    """Yield up to ``max_pages`` pages as RGB images, ``long_side_px`` on the
    long side (images are only ever shrunk). One page is held at a time, so a
    long document does not fill memory."""
    path = Path(path)
    if _pageable_extension(path) != ".pdf":
        with Image.open(path) as source:
            source.seek(0)  # multi-frame TIFFs: first frame only
            image = source.convert("RGB")
        image.thumbnail((long_side_px, long_side_px))  # shrinks only, never upscales
        yield image
        return

    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        for index in range(min(len(pdf), max_pages)):
            page = pdf[index]
            try:
                width, height = page.get_size()
                bitmap = page.render(scale=long_side_px / max(width, height))
                image = bitmap.to_pil().convert("RGB")  # a copy, independent of the bitmap
            finally:
                page.close()
            yield image
    finally:
        pdf.close()


def render_thumbnail(path: Path, long_side_px: int = 320, jpeg_quality: int = 80) -> bytes:
    """A JPEG of page 1, at most ``long_side_px`` on its long side."""
    path = Path(path)
    if _pageable_extension(path) == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            page = pdf[0]
            try:
                width, height = page.get_size()
                # Render a little larger, then shrink to an exact long side.
                image = page.render(scale=1.25 * long_side_px / max(width, height)).to_pil()
            finally:
                page.close()
        finally:
            pdf.close()
    else:
        with Image.open(path) as source:
            source.seek(0)
            image = source.convert("RGB")

    image = image.convert("RGB")
    image.thumbnail((long_side_px, long_side_px))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=jpeg_quality)
    return buffer.getvalue()


def render_pages(
    path: Path,
    max_pages: int = 30,
    long_side_px: int = 1600,
    jpeg_quality: int = 85,
) -> dict:
    """Render up to ``max_pages`` pages of a PDF or image.

    Returns ``{"page_count", "rendered_pages", "pages", "note"}`` where each
    page is ``{"page", "width_px", "height_px", "image"}`` and ``image`` is a
    JPEG data URL. ``note`` explains when pages were left out.
    """
    path = Path(path)
    page_count = count_pages(path)
    pages = [
        _page_entry(number, image, jpeg_quality)
        for number, image in enumerate(iter_page_images(path, max_pages, long_side_px), start=1)
    ]

    note = None
    if page_count > len(pages):
        note = f"Showing the first {len(pages)} of {page_count} pages."

    return {
        "page_count": page_count,
        "rendered_pages": len(pages),
        "pages": pages,
        "note": note,
    }
