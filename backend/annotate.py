"""Draw a run's bounding boxes onto its pages and package them for download.

The ZIP follows the author's earlier deliverable: for every page a clean
``page_0001.png`` and a ``page_0001_bbox.png`` with the boxes drawn on it.
The "black" style is that deliverable's look (thin black outlines, no fill,
no labels); "kind" uses the viewer's colours.
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageDraw

from backend.pages import iter_page_images

# Same values as frontend/src/lib/boxes.ts KIND_COLORS.
KIND_COLORS = {
    "title": "#6366f1",
    "text": "#0ea5e9",
    "table": "#10b981",
    "figure": "#f59e0b",
    "list": "#ec4899",
    "header_footer": "#94a3b8",
    "other": "#64748b",
}
# Same values as frontend/src/lib/agreement.ts AGREEMENT_COLORS.
AGREEMENT_COLORS = {
    "agree": "#10b981",
    "mixed": "#f59e0b",
    "disagree": "#ef4444",
    "unchecked": "#94a3b8",
}
STYLES = ("black", "kind")
FILL_ALPHA = round(255 * 0.12)
# Same long side as the viewer's page images, so downloads match the screen.
LONG_SIDE_PX = 1600
PNG_COMPRESS_LEVEL = 3  # pages are mostly white; faster than the default 6 for little size


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _rect(box: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """The box in pixels as an inclusive (x0, y0, x1, y1), kept inside the image."""
    x0 = min(max(round(box["x0"] * width), 0), width - 1)
    y0 = min(max(round(box["y0"] * height), 0), height - 1)
    x1 = min(max(round(box["x1"] * width) - 1, x0), width - 1)
    y1 = min(max(round(box["y1"] * height) - 1, y0), height - 1)
    return x0, y0, x1, y1


def _draw(image: Image.Image, boxes: list[dict], colors: list[tuple[int, int, int]], tint: bool) -> Image.Image:
    """A new RGB image with each box outlined in its colour (and lightly filled when `tint`)."""
    drawn = image.convert("RGB")  # always a new image, even when already RGB
    line_width = max(2, round(max(drawn.size) / 800))
    rects = [_rect(box, drawn.width, drawn.height) for box in boxes]

    if tint and rects:
        overlay = Image.new("RGBA", drawn.size, (0, 0, 0, 0))
        fill = ImageDraw.Draw(overlay)
        for rect, color in zip(rects, colors):
            fill.rectangle(rect, fill=(*color, FILL_ALPHA))
        drawn = Image.alpha_composite(drawn.convert("RGBA"), overlay).convert("RGB")

    pen = ImageDraw.Draw(drawn)
    for rect, color in zip(rects, colors):
        pen.rectangle(rect, outline=color, width=line_width)
    return drawn


def draw_boxes(image: Image.Image, boxes: list[dict], style: str) -> Image.Image:
    """A new RGB image with the boxes drawn on it; ``image`` is not changed."""
    if style not in STYLES:
        raise ValueError("Unknown style.")
    if style == "black":
        return _draw(image, boxes, [(0, 0, 0)] * len(boxes), tint=False)
    colors = [_rgb(KIND_COLORS.get(box["kind"], KIND_COLORS["other"])) for box in boxes]
    return _draw(image, boxes, colors, tint=True)


def draw_agreement(image: Image.Image, boxes: list[dict], statuses: dict[int, str]) -> Image.Image:
    """The boxes coloured by agreement status (keyed by index into `boxes`); no status is grey."""
    colors = [_rgb(AGREEMENT_COLORS.get(statuses.get(index, "unchecked"), AGREEMENT_COLORS["unchecked"]))
              for index in range(len(boxes))]
    return _draw(image, boxes, colors, tint=True)


def _annotated_pages(path: Path, boxes: list[dict], style: str, max_pages: int) -> Iterator[tuple[int, Image.Image, Image.Image]]:
    """(page number, clean page, page with boxes), one page at a time."""
    if style not in STYLES:
        raise ValueError("Unknown style.")
    for number, page in enumerate(iter_page_images(path, max_pages, LONG_SIDE_PX), start=1):
        yield number, page, draw_boxes(page, [b for b in boxes if b["page"] == number], style)


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=PNG_COMPRESS_LEVEL)
    return buffer.getvalue()


def annotated_zip(path: Path, boxes: list[dict], style: str, max_pages: int = 100) -> bytes:
    """``page_0001.png`` and ``page_0001_bbox.png`` per page, at the archive root."""
    buffer = io.BytesIO()
    # PNGs are already compressed, so the archive only stores them.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for number, page, drawn in _annotated_pages(Path(path), boxes, style, max_pages):
            archive.writestr(f"page_{number:04d}.png", _png(page))
            archive.writestr(f"page_{number:04d}_bbox.png", _png(drawn))
    return buffer.getvalue()


def annotated_pdf(path: Path, boxes: list[dict], style: str, max_pages: int = 100) -> bytes:
    """One PDF page per rendered page, with the boxes drawn on it.

    Pages are appended to a temporary file one at a time (Pillow's ``append``
    mode): ``save_all`` would hold every page bitmap in memory at once, about
    6 MB per page at this size.
    """
    with tempfile.TemporaryDirectory(prefix="parsebench-pdf-") as folder:
        target = Path(folder) / "annotated.pdf"
        for number, _page, drawn in _annotated_pages(Path(path), boxes, style, max_pages):
            drawn.save(target, format="PDF", resolution=150.0, append=number > 1)
        return target.read_bytes()
