"""Normalised bounding boxes for every parser ParseBench runs.

Each parser describes layout in its own way (LiteParse in 72-DPI points from
the top-left, Docling in points that are often measured from the bottom-left,
LlamaParse in page units, Azure in inches or pixels as polygons). The mappers
here turn all of them into one shape the frontend can draw:

    {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2,
     "kind": "title", "level": "block", "text": "INVOICE"}

Coordinates are fractions of the page (0..1) with the origin at the top-left,
so they line up with a page image of any resolution.

The mappers only read attributes with getattr, so they accept real SDK objects
and plain test fixtures alike, and this module imports no parser SDK.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

KINDS = ("title", "text", "table", "figure", "list", "header_footer", "other")
LEVELS = ("block", "line", "word")
# Long enough that a block's text can be compared across parsers. Runs saved
# before this was raised were cut at OLD_MAX_TEXT_CHARS.
MAX_TEXT_CHARS = 5000
OLD_MAX_TEXT_CHARS = 300

_SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")
_HTML_TABLE = re.compile(r"<table\b", re.IGNORECASE)


def _value(obj: Any) -> Any:
    """Return an enum's value, or the object itself."""
    return getattr(obj, "value", obj)


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def make_box(
    page: int,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    page_width: float,
    page_height: float,
    kind: str,
    level: str,
    text: str | None,
    confidence: float | None = None,
) -> dict | None:
    """Normalise one absolute, top-left-origin rectangle to page fractions.

    Returns None when the page size is unusable or the box has no area after
    clamping to the page. `confidence` (0-1, from the parser's OCR) is kept
    only when the parser gave one.
    """
    try:
        width = float(page_width)
        height = float(page_height)
        left, right = sorted((float(x0), float(x1)))
        top, bottom = sorted((float(y0), float(y1)))
    except (TypeError, ValueError):
        return None

    if width <= 0 or height <= 0:
        return None

    nx0, nx1 = _clamp(left / width), _clamp(right / width)
    ny0, ny1 = _clamp(top / height), _clamp(bottom / height)
    if nx1 - nx0 <= 0 or ny1 - ny0 <= 0:
        return None

    box = {
        "page": int(page),
        "x0": round(nx0, 4),
        "y0": round(ny0, 4),
        "x1": round(nx1, 4),
        "y1": round(ny1, 4),
        "kind": kind if kind in KINDS else "other",
        "level": level,
        "text": (text or "")[:MAX_TEXT_CHARS],
    }
    if confidence is not None:
        try:
            box["confidence"] = round(float(confidence), 4)
        except (TypeError, ValueError):
            pass
    return box


def _append(boxes: list[dict], box: dict | None) -> None:
    if box is not None:
        boxes.append(box)


def levels_of(boxes: Iterable[dict]) -> list[str]:
    """Levels present in boxes, in block → line → word order."""
    present = {box.get("level") for box in boxes}
    return [level for level in LEVELS if level in present]


def finest_level_count(boxes: list[dict]) -> tuple[str | None, int]:
    """The most detailed level present (word > line > block) and how many
    boxes are at it. Same rule as the frontend's finestCount."""
    levels = levels_of(boxes)
    if not levels:
        return None, 0
    finest = levels[-1]
    return finest, sum(1 for box in boxes if box.get("level") == finest)


def count_markdown_tables(markdown: str) -> int:
    """Count Markdown pipe tables (with a --- separator row) and HTML tables."""
    if not markdown:
        return 0

    count = 0
    block: list[str] = []

    def close_block() -> int:
        if not block:
            return 0
        rows = [
            [cell.strip() for cell in line.strip()[1:-1].split("|")]
            for line in block
        ]
        has_separator = any(all(_SEPARATOR_CELL.match(c) for c in row) for row in rows)
        has_content = any(not all(_SEPARATOR_CELL.match(c) for c in row) for row in rows)
        return 1 if has_separator and has_content else 0

    for line in markdown.splitlines():
        stripped = line.strip()
        if len(stripped) > 1 and stripped.startswith("|") and stripped.endswith("|"):
            block.append(stripped)
        else:
            count += close_block()
            block = []
    count += close_block()

    return count + len(_HTML_TABLE.findall(markdown))


# --- LiteParse -------------------------------------------------------------

_LITEPARSE_KINDS = {
    "heading": "title",
    "paragraph": "text",
    "list_item": "list",
    "table": "table",
    "figure": "figure",
    "code": "text",
    "grid_fallback": "other",
}


def _rect_box(page, rect, width, height, kind, level, text, confidence=None):
    x, y = getattr(rect, "x", None), getattr(rect, "y", None)
    w, h = getattr(rect, "width", None), getattr(rect, "height", None)
    if None in (x, y, w, h):
        return None
    return make_box(page, x, y, x + w, y + h, width, height, kind, level, text, confidence)


def boxes_from_liteparse(result: Any) -> list[dict]:
    """Blocks (with kinds), text lines and words from a LiteParse ParseResult."""
    boxes: list[dict] = []

    for page in getattr(result, "pages", None) or []:
        number = getattr(page, "page_num", 1)
        width, height = getattr(page, "width", 0), getattr(page, "height", 0)

        for block in getattr(page, "blocks", None) or []:
            kind = getattr(block, "kind", None)
            bbox = getattr(block, "bbox", None)
            if kind == "rule" or bbox is None:
                continue
            text = getattr(block, "text", None) or "\n".join(getattr(block, "lines", None) or [])
            _append(boxes, _rect_box(number, bbox, width, height,
                                     _LITEPARSE_KINDS.get(kind, "other"), "block", text))

        for item in getattr(page, "text_items", None) or []:
            # OCR'd lines carry a confidence; native PDF text has None.
            confidence = getattr(item, "confidence", None)
            _append(boxes, _rect_box(number, item, width, height, "text", "line",
                                     getattr(item, "text", ""), confidence))
            for word in getattr(item, "words", None) or []:
                _append(boxes, _rect_box(number, word, width, height, "text", "word",
                                         getattr(word, "text", ""), confidence))

    return boxes


def liteparse_table_count(result: Any) -> int | None:
    """Table blocks across pages, or None when blocks weren't extracted."""
    pages = getattr(result, "pages", None) or []
    block_lists = [getattr(page, "blocks", None) for page in pages]
    if all(blocks is None for blocks in block_lists):
        return None
    return sum(
        1
        for blocks in block_lists
        for block in blocks or []
        if getattr(block, "kind", None) == "table"
    )


# --- Docling ---------------------------------------------------------------

_DOCLING_KINDS = {
    "title": "title",
    "section_header": "title",
    "text": "text",
    "paragraph": "text",
    "caption": "text",
    "footnote": "text",
    "table": "table",
    "picture": "figure",
    "list_item": "list",
    "page_header": "header_footer",
    "page_footer": "header_footer",
}


def _docling_items(document: Any):
    """Iterate every item, including page headers/footers (Docling's
    "furniture" layer, which iterate_items skips by default)."""
    try:
        from docling_core.types.doc.document import ContentLayer
    except ImportError:  # pragma: no cover - docling is installed in the app
        return document.iterate_items()
    return document.iterate_items(included_content_layers=set(ContentLayer))


def _docling_table_text(item: Any) -> str:
    """A table's cell text, row by row (cells in a row joined by spaces)."""
    cells = getattr(getattr(item, "data", None), "table_cells", None) or []
    rows: dict[int, list[tuple[int, str]]] = {}
    for cell in cells:
        row = getattr(cell, "start_row_offset_idx", 0) or 0
        col = getattr(cell, "start_col_offset_idx", 0) or 0
        rows.setdefault(row, []).append((col, getattr(cell, "text", "") or ""))
    return "\n".join(
        " ".join(text for _col, text in sorted(rows[row], key=lambda cell: cell[0]) if text)
        for row in sorted(rows)
    )


def boxes_from_docling(document: Any) -> list[dict]:
    """One block box per provenance entry of every Docling document item."""
    boxes: list[dict] = []
    pages = getattr(document, "pages", None) or {}

    for item, _level in _docling_items(document):
        label = str(_value(getattr(item, "label", "")) or "").lower()
        kind = _DOCLING_KINDS.get(label, "other")
        text = getattr(item, "text", None) or _docling_table_text(item)

        for prov in getattr(item, "prov", None) or []:
            page_no = getattr(prov, "page_no", None)
            page = pages.get(page_no)
            bbox = getattr(prov, "bbox", None)
            size = getattr(page, "size", None)
            if bbox is None or size is None:
                continue

            width, height = getattr(size, "width", 0), getattr(size, "height", 0)
            origin = str(_value(getattr(bbox, "coord_origin", "TOPLEFT")) or "").upper()
            top, bottom = getattr(bbox, "t", None), getattr(bbox, "b", None)
            if top is None or bottom is None:
                continue
            if "BOTTOM" in origin:
                top, bottom = height - top, height - bottom

            _append(boxes, make_box(page_no, getattr(bbox, "l", 0), top,
                                    getattr(bbox, "r", 0), bottom,
                                    width, height, kind, "block", text))

    return boxes


def docling_table_count(document: Any) -> int:
    return len(getattr(document, "tables", None) or [])


# --- LlamaParse ------------------------------------------------------------

_LLAMAPARSE_KINDS = {
    "heading": "title",
    "text": "text",
    "table": "table",
    "image": "figure",
    "list": "list",
    "header": "header_footer",
    "footer": "header_footer",
    "code": "other",
    "link": "other",
}


def _llamaparse_pages(result: Any) -> list:
    items_root = getattr(result, "items", None)
    return list(getattr(items_root, "pages", None) or []) if items_root is not None else []


def boxes_from_llamaparse(result: Any) -> list[dict]:
    """Block boxes from LlamaParse's expanded items (one box per bbox entry)."""
    boxes: list[dict] = []

    for page in _llamaparse_pages(result):
        items = getattr(page, "items", None)
        if not items:  # failed pages carry no items
            continue
        number = getattr(page, "page_number", 1)
        width, height = getattr(page, "page_width", 0), getattr(page, "page_height", 0)

        for item in items:
            kind = _LLAMAPARSE_KINDS.get(getattr(item, "type", None), "other")
            text = getattr(item, "value", None) or getattr(item, "md", None) or ""
            if not isinstance(text, str):
                text = str(text)
            for bb in getattr(item, "bbox", None) or []:
                x, y = getattr(bb, "x", None), getattr(bb, "y", None)
                w, h = getattr(bb, "w", None), getattr(bb, "h", None)
                if None in (x, y, w, h):
                    continue
                _append(boxes, make_box(number, x, y, x + w, y + h, width, height,
                                        kind, "block", text))

    return boxes


def llamaparse_table_count(result: Any, markdown: str) -> int:
    """Table items when LlamaParse returned items, else tables in the Markdown."""
    pages_with_items = [
        page for page in _llamaparse_pages(result) if getattr(page, "items", None)
    ]
    if pages_with_items:
        return sum(
            1
            for page in pages_with_items
            for item in page.items
            if getattr(item, "type", None) == "table"
        )
    return count_markdown_tables(markdown)


# --- Azure Document Intelligence -------------------------------------------

_AZURE_ROLES = {
    "title": "title",
    "sectionHeading": "title",
    "pageHeader": "header_footer",
    "pageFooter": "header_footer",
    "pageNumber": "header_footer",
    "footnote": "other",
}


def _polygon_box(page_number, polygon, page_sizes, kind, level, text, confidence=None):
    size = page_sizes.get(page_number)
    if size is None or not polygon or len(polygon) < 4:
        return None
    xs, ys = polygon[0::2], polygon[1::2]
    return make_box(page_number, min(xs), min(ys), max(xs), max(ys),
                    size[0], size[1], kind, level, text, confidence)


def _region_boxes(boxes, element, page_sizes, kind, text):
    for region in getattr(element, "bounding_regions", None) or []:
        _append(boxes, _polygon_box(getattr(region, "page_number", None),
                                    getattr(region, "polygon", None),
                                    page_sizes, kind, "block", text))


def boxes_from_azure(result: Any) -> list[dict]:
    """Paragraphs, tables and figures (block), lines and words from an Azure
    AnalyzeResult. Polygons use the page's own unit (inch or pixel), so each
    page is normalised by its own width and height."""
    boxes: list[dict] = []
    pages = getattr(result, "pages", None) or []
    page_sizes = {
        getattr(page, "page_number", None): (getattr(page, "width", 0), getattr(page, "height", 0))
        for page in pages
    }

    for paragraph in getattr(result, "paragraphs", None) or []:
        role = getattr(paragraph, "role", None)
        _region_boxes(boxes, paragraph, page_sizes, _AZURE_ROLES.get(role, "text") if role else "text",
                      getattr(paragraph, "content", ""))

    for table in getattr(result, "tables", None) or []:
        label = f"Table {getattr(table, 'row_count', '?')}×{getattr(table, 'column_count', '?')}"
        _region_boxes(boxes, table, page_sizes, "table", label)

    for figure in getattr(result, "figures", None) or []:
        caption = getattr(figure, "caption", None)
        _region_boxes(boxes, figure, page_sizes, "figure", getattr(caption, "content", None) or "")

    for page in pages:
        number = getattr(page, "page_number", None)
        for line in getattr(page, "lines", None) or []:
            _append(boxes, _polygon_box(number, getattr(line, "polygon", None), page_sizes,
                                        "text", "line", getattr(line, "content", "")))
        for word in getattr(page, "words", None) or []:
            _append(boxes, _polygon_box(number, getattr(word, "polygon", None), page_sizes,
                                        "text", "word", getattr(word, "content", ""),
                                        getattr(word, "confidence", None)))

    return boxes


def azure_table_count(result: Any) -> int:
    return len(getattr(result, "tables", None) or [])
