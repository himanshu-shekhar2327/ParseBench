"""Run one parser on one file and return Markdown plus normalised boxes.

Local parsers (LiteParse, Docling) share the machine's CPU, so only one of
them runs at a time (LOCAL_PARSER_LOCK). Their latency is measured inside the
lock, so time spent waiting for the other parser is never counted. Cloud
parsers don't take the lock.

Loaded models are kept for the life of the process: a run that includes model
loading is reported with ``cold_start=True``.

With PARSEBENCH_LOW_MEMORY=1 (small hosts, e.g. Render's free plan with
512 MB) LiteParse's worker is stopped after every run: it keeps ~190 MB after
a big PDF. Each run then starts a fresh worker and counts as a cold start.

Every parser stops at PARSE_TIME_LIMIT_SECONDS. LiteParse runs in a one-worker
pool with a hard deadline, so a stuck parse is killed and frees the lock.
Docling stops between page batches and keeps the pages it finished (the run
is then "partial"). For the cloud parsers ParseBench stops waiting; the job
may still finish on the provider's side.
"""

from __future__ import annotations

import atexit
import contextlib
import os
import re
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

PARSE_TIME_LIMIT_SECONDS = 600
_LIMIT_MINUTES = PARSE_TIME_LIMIT_SECONDS // 60

LLAMAPARSE_TIER = "fast"
LLAMAPARSE_NO_BOXES_NOTE = f"LlamaParse returned no item boxes at the '{LLAMAPARSE_TIER}' tier."


class ParserTimeout(Exception):
    """A parser ran past its deadline and was stopped."""


class ParseOutput(TypedDict):
    markdown: str
    boxes: list[dict]
    table_count: int | None
    boxes_note: str | None
    cold_start: bool
    #: Set when the parser stopped at the time limit and kept what it finished.
    partial_note: str | None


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


def close_parsers() -> None:
    """Shut down cached parsers that hold resources (LiteParse's worker pool).

    Runs at interpreter exit: left to garbage collection during shutdown, the
    pool's pipes can't be closed and Python aborts with a core dump.
    """
    with _instances_lock:
        instances = list(_instances.values())
    for instance in instances:
        close = getattr(instance, "close", None)
        if callable(close):
            close()


atexit.register(close_parsers)


def low_memory() -> bool:
    return os.environ.get("PARSEBENCH_LOW_MEMORY", "").strip().lower() in ("1", "true", "yes")


def _release(name: str) -> None:
    """Stop and forget a cached parser; the next run creates a new one."""
    with _instances_lock:
        instance = _instances.pop(name, None)
    close = getattr(instance, "close", None)
    if callable(close):
        close()


def _new_liteparse():
    from liteparse import LiteParse

    return LiteParse(
        output_format="markdown",
        quiet=True,
        extract_blocks=True,
        emit_word_boxes=True,
        pool_size=1,
        parse_timeout=PARSE_TIME_LIMIT_SECONDS,
    )


def _new_docling():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import ThreadedPdfPipelineOptions
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    # PDFs and images go through Docling's PDF pipeline, the only one with a
    # time limit; ThreadedPdfPipelineOptions() is that pipeline's own default.
    def options():
        return ThreadedPdfPipelineOptions(document_timeout=PARSE_TIME_LIMIT_SECONDS)

    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=options()),
        InputFormat.IMAGE: ImageFormatOption(pipeline_options=options()),
    })


def parse_with_liteparse(file_path: Path) -> ParseOutput:
    from liteparse import ParseTimeoutError

    parser, cold_start = _cached("liteparse", _new_liteparse)
    try:
        result = parser.parse(file_path)
    except ParseTimeoutError:
        raise ParserTimeout(f"LiteParse took longer than {_LIMIT_MINUTES} minutes and was stopped.") from None
    finally:
        if low_memory():
            _release("liteparse")
    return {
        "markdown": result.text or "",
        "boxes": boxes_from_liteparse(result),
        "table_count": liteparse_table_count(result),
        "boxes_note": None,
        "cold_start": cold_start,
        "partial_note": None,
    }


def _loaded_pipelines(converter) -> int | None:
    pipelines = getattr(converter, "initialized_pipelines", None)
    return None if pipelines is None else len(pipelines)


_PAGES_DONE = re.compile(r"processed (\d+)/(\d+) pages", re.IGNORECASE)


def _is_timeout(error) -> bool:
    category = getattr(error, "category", None)
    return str(getattr(category, "value", category)).lower() == "timeout"


def _docling_partial_note(conversion) -> str | None:
    """The note for a conversion Docling stopped at its time limit, else None.

    When the page loop runs out of time, Docling adds one "timeout" error per
    unfinished page (with its page number) and then a summary saying how many
    pages it processed. A timeout with neither (the reading-order step running
    late after every page was done) leaves the output complete, so it is not
    a partial run; nor is a summary that counts every page.
    """
    timeouts = [error for error in getattr(conversion, "errors", None) or [] if _is_timeout(error)]
    for error in timeouts:
        counts = _PAGES_DONE.search(getattr(error, "error_message", "") or "")
        if counts:
            done, total = (int(number) for number in counts.groups())
            if done >= total:
                return None
            return (f"Docling stopped at the {_LIMIT_MINUTES}-minute limit after {done} of {total} pages. "
                    "The output covers those pages only.")
    if any(getattr(error, "page_no", None) is not None for error in timeouts):
        return (f"Docling stopped at the {_LIMIT_MINUTES}-minute limit. "
                "The output covers only the pages it finished.")
    return None


def parse_with_docling(file_path: Path) -> ParseOutput:
    # Docling loads a pipeline (and its models) per file format inside the
    # first convert() for that format, so a run is cold when it adds one.
    converter, created_now = _cached("docling", _new_docling)
    before = _loaded_pipelines(converter)
    conversion = converter.convert(file_path)
    after = _loaded_pipelines(converter)
    cold_start = created_now if before is None or after is None else after > before
    document = conversion.document
    return {
        "markdown": document.export_to_markdown(),
        "boxes": boxes_from_docling(document),
        "table_count": docling_table_count(document),
        "boxes_note": None,
        "cold_start": cold_start,
        "partial_note": _docling_partial_note(conversion),
    }


def _cloud_timeout(name: str, where: str) -> ParserTimeout:
    return ParserTimeout(
        f"{name} took longer than {_LIMIT_MINUTES} minutes, so ParseBench stopped waiting. "
        f"The job may still finish, and be billed, in {where}."
    )


def parse_with_llamaparse(file_path: Path) -> ParseOutput:
    from llama_cloud import LlamaCloud, PollingTimeoutError

    if not os.environ.get("LLAMA_CLOUD_API_KEY"):
        raise RuntimeError("LlamaParse is not configured on the server.")

    client = LlamaCloud()
    uploaded = client.files.create(file=str(file_path), purpose="parse")
    try:
        result = client.parsing.parse(
            file_id=uploaded.id,
            tier=LLAMAPARSE_TIER,
            version="latest",
            expand=["markdown", "items"],
            timeout=PARSE_TIME_LIMIT_SECONDS,
        )
    except PollingTimeoutError:
        raise _cloud_timeout("LlamaParse", "LlamaCloud") from None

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
        "partial_note": None,
    }


def parse_with_azure(file_path: Path) -> ParseOutput:
    from parsers.azure_parser import analyze_layout

    try:
        result = analyze_layout(file_path, timeout=PARSE_TIME_LIMIT_SECONDS)
    except TimeoutError:
        raise _cloud_timeout("Azure Document Intelligence", "Azure") from None
    return {
        "markdown": result.content or "",
        "boxes": boxes_from_azure(result),
        "table_count": azure_table_count(result),
        "boxes_note": None,
        "cold_start": False,
        "partial_note": None,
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
