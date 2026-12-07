"""Run one parser on one file and return Markdown plus normalised boxes.

Local parsers (LiteParse, Docling) share the machine's CPU, so only one of
them runs at a time (LOCAL_PARSER_LOCK). Their latency is measured inside the
lock, so time spent waiting for the other parser is never counted. Cloud
parsers don't take the lock.

Loaded models are kept for the life of the process: the first run of a local
parser includes model loading and is reported with ``cold_start=True``.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from pathlib import Path
from typing import Callable, TypedDict

from backend.boxes import (
    azure_table_count,
    boxes_from_azure,
    boxes_from_docling,
    boxes_from_liteparse,
    boxes_from_llamaparse,
    docling_table_count,
    liteparse_table_count,
    llamaparse_table_count,
)

LOCAL_PARSERS = {"liteparse", "docling"}
LOCAL_PARSER_LOCK = threading.Lock()

LLAMAPARSE_TIER = "fast"
LLAMAPARSE_NO_BOXES_NOTE = f"LlamaParse returned no item boxes at the '{LLAMAPARSE_TIER}' tier."


class ParseOutput(TypedDict):
    markdown: str
    boxes: list[dict]
    table_count: int | None
    boxes_note: str | None
    cold_start: bool


_instances: dict[str, object] = {}
_instances_lock = threading.Lock()


def _cached(name: str, factory: Callable[[], object]) -> tuple[object, bool]:
    """Return (instance, created_now) for a process-wide parser instance."""
    with _instances_lock:
        if name in _instances:
            return _instances[name], False
        instance = factory()
        _instances[name] = instance
        return instance, True


def _new_liteparse():
    from liteparse import LiteParse

    return LiteParse(
        output_format="markdown",
        quiet=True,
        extract_blocks=True,
        emit_word_boxes=True,
    )


def _new_docling():
    from docling.document_converter import DocumentConverter

    return DocumentConverter()


def parse_with_liteparse(file_path: Path) -> ParseOutput:
    parser, cold_start = _cached("liteparse", _new_liteparse)
    result = parser.parse(file_path)
    return {
        "markdown": result.text or "",
        "boxes": boxes_from_liteparse(result),
        "table_count": liteparse_table_count(result),
        "boxes_note": None,
        "cold_start": cold_start,
    }


def parse_with_docling(file_path: Path) -> ParseOutput:
    converter, cold_start = _cached("docling", _new_docling)
    document = converter.convert(file_path).document
    return {
        "markdown": document.export_to_markdown(),
        "boxes": boxes_from_docling(document),
        "table_count": docling_table_count(document),
        "boxes_note": None,
        "cold_start": cold_start,
    }


def parse_with_llamaparse(file_path: Path) -> ParseOutput:
    from llama_cloud import LlamaCloud

    if not os.environ.get("LLAMA_CLOUD_API_KEY"):
        raise RuntimeError("LlamaParse is not configured on the server.")

    client = LlamaCloud()
    uploaded = client.files.create(file=str(file_path), purpose="parse")
    result = client.parsing.parse(
        file_id=uploaded.id,
        tier=LLAMAPARSE_TIER,
        version="latest",
        expand=["markdown", "items"],
    )

    pages = getattr(getattr(result, "markdown", None), "pages", None) or []
    page_texts = [
        page.markdown
        for page in pages
        if getattr(page, "success", True) and getattr(page, "markdown", None)
    ]
    if not page_texts:
        raise RuntimeError("LlamaParse returned no successful Markdown pages.")

    markdown = "\n\n".join(page_texts)
    boxes = boxes_from_llamaparse(result)
    return {
        "markdown": markdown,
        "boxes": boxes,
        "table_count": llamaparse_table_count(result, markdown),
        "boxes_note": None if boxes else LLAMAPARSE_NO_BOXES_NOTE,
        "cold_start": False,
    }


def parse_with_azure(file_path: Path) -> ParseOutput:
    from parsers.azure_parser import analyze_layout

    result = analyze_layout(file_path)
    return {
        "markdown": result.content or "",
        "boxes": boxes_from_azure(result),
        "table_count": azure_table_count(result),
        "boxes_note": None,
        "cold_start": False,
    }


PARSER_FUNCTIONS: dict[str, Callable[[Path], ParseOutput]] = {
    "liteparse": parse_with_liteparse,
    "docling": parse_with_docling,
    "llamaparse": parse_with_llamaparse,
    "azure": parse_with_azure,
}


def run_parser(parser_id: str, path: Path) -> tuple[ParseOutput, float]:
    """Run a parser and return (output, latency_seconds).

    Local parsers hold LOCAL_PARSER_LOCK; the clock starts after the lock is
    acquired, so the latency covers only this parser's own work.
    """
    function = PARSER_FUNCTIONS[parser_id]
    guard = LOCAL_PARSER_LOCK if parser_id in LOCAL_PARSERS else contextlib.nullcontext()
    with guard:
        started = time.perf_counter()
        output = function(path)
        elapsed = time.perf_counter() - started
    return output, elapsed
