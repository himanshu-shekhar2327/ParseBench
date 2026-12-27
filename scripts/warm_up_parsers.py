"""Run each local parser once on a small generated PDF and PNG.

The first run of LiteParse and Docling downloads OCR data and layout models.
The Dockerfile runs this at build time, so the image ships with them and the
first visitor does not wait for the downloads.

Usage, from the repository root:
    python scripts/warm_up_parsers.py              every local parser
    python scripts/warm_up_parsers.py liteparse    only the parsers named
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.parser_runs import close_parsers, run_parser  # noqa: E402

LOCAL_PARSERS = ("liteparse", "docling")
TEXT = "ParseBench warm-up: Invoice 1042, total 318.50"


def make_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    page = canvas.Canvas(str(path), pagesize=A4)
    page.setFont("Helvetica", 14)
    page.drawString(72, 760, TEXT)
    page.save()


def make_png(path: Path) -> None:
    """A text image with no text layer, so both parsers have to run OCR."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1240, 400), "white")
    ImageDraw.Draw(image).text((60, 160), TEXT, fill="black", font=ImageFont.load_default(size=40))
    image.save(path)


def main(argv: list[str] | None = None) -> int:
    names = sys.argv[1:] if argv is None else argv
    unknown = [name for name in names if name not in LOCAL_PARSERS]
    if unknown:
        print(f"Unknown local parser: {', '.join(unknown)}. Choose from: {', '.join(LOCAL_PARSERS)}")
        return 2
    parsers = names or list(LOCAL_PARSERS)
    failures = 0
    with tempfile.TemporaryDirectory(prefix="parsebench_warmup_") as folder:
        documents = [Path(folder) / "warmup.pdf", Path(folder) / "warmup.png"]
        make_pdf(documents[0])
        make_png(documents[1])
        for parser_id in parsers:
            for document in documents:
                try:
                    output, seconds = run_parser(parser_id, document)
                except Exception as error:  # report every parser, then fail the build
                    failures += 1
                    print(f"{parser_id} {document.suffix}: FAILED {type(error).__name__}: {error}")
                    continue
                found = "found" if "1042" in output["markdown"] else "did NOT find"
                print(f"{parser_id} {document.suffix}: {seconds:.1f} s, {found} the test text")
    close_parsers()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
