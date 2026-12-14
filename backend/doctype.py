"""Is a document digital (has a text layer), scanned, or a mix?

A PDF page with no text-layer characters is counted as scanned: every parser
has to read it with OCR. Images are scanned by nature; Office files are
digital.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from backend.pages import PAGEABLE_EXTENSIONS


def _result(kind: str, pages: int | None, scanned: int) -> dict:
    return {"type": kind, "pages": pages, "scanned_pages": scanned}


def document_type(path: Path, extension: str) -> dict | None:
    """{"type": "digital" | "scanned" | "mixed", "pages", "scanned_pages"},
    or None when a PDF cannot be read."""
    extension = extension.lower()
    if extension != ".pdf":
        if extension in PAGEABLE_EXTENSIONS:
            return _result("scanned", 1, 1)
        return _result("digital", None, 0)
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    result = _pdf_type(str(Path(path).resolve()), stat.st_size, stat.st_mtime_ns)
    return None if result is None else dict(result)


# Loading a page of a large drawing can take seconds in pdfium, and stored
# copies never change, so each file is checked once (keyed by size and mtime).
@lru_cache(maxsize=256)
def _pdf_type(path: str, _size: int, _mtime_ns: int) -> dict | None:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception:
        return None
    try:
        pages = len(pdf)
        scanned = 0
        for index in range(pages):
            page = pdf[index]
            textpage = page.get_textpage()
            try:
                if textpage.count_chars() == 0:
                    scanned += 1
            finally:
                textpage.close()
                page.close()
    except Exception:
        return None
    finally:
        pdf.close()

    if scanned == 0:
        return _result("digital", pages, 0)
    return _result("scanned" if scanned == pages else "mixed", pages, scanned)
