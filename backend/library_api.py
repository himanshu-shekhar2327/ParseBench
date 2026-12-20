"""Endpoints for saved runs and documents (Runs history and Documents pages).

Everything here reads from backend.history; nothing here runs a parser.
"""

from __future__ import annotations

from datetime import date
from functools import partial
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from backend import deploy, history, samples
from backend.agreement import compare_runs
from backend.annotate import LONG_SIDE_PX, STYLES, annotated_pdf, annotated_zip, draw_agreement
from backend.pages import (
    PAGEABLE_EXTENSIONS,
    UNSUPPORTED_MESSAGE,
    UnsupportedPagesFormat,
    iter_page_images,
    render_pages,
    render_thumbnail,
)
from backend.recommend import recommendation_for, report_inputs
from backend.report import build_report

router = APIRouter(prefix="/api")

RUN_NOT_FOUND = "Run not found."
DOCUMENT_NOT_FOUND = "Document not found."
MISSING_COPY = "The stored copy of this document is missing."
BOX_LEVELS = ("block", "line", "word")  # coarsest first
ANNOTATED_FORMATS = {"zip": ("application/zip", annotated_zip), "pdf": ("application/pdf", annotated_pdf)}


def _filters(q, parser, status, document) -> dict:
    return {"q": q, "parser": parser, "status": status, "document": document}


@router.get("/runs")
def list_runs(
    q: str | None = None,
    parser: str | None = None,
    status: str | None = None,
    document: str | None = None,
    sort: str = "created_at",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
):
    deploy.forget_old_documents()
    try:
        runs, total = history.list_runs(
            **_filters(q, parser, status, document), sort=sort, order=order, limit=limit, offset=offset
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown sort.") from None
    return {"runs": runs, "total": total}


# Declared before /runs/{run_id}, which would otherwise capture it.
@router.get("/runs/export.csv")
def export_runs(
    q: str | None = None,
    parser: str | None = None,
    status: str | None = None,
    document: str | None = None,
    sort: str = "created_at",
    order: str = "desc",
):
    try:
        text = history.runs_csv(**_filters(q, parser, status, document), sort=sort, order=order)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown sort.") from None
    return Response(
        content=text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="parsebench-runs.csv"'},
    )


@router.get("/runs/{run_id}")
def get_run(run_id: int):
    run = history.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    return run


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int):
    if not history.delete_run(run_id):
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    return Response(status_code=204)


def _attachment(filename: str) -> str:
    """A Content-Disposition value; non-ASCII names use RFC 5987 encoding."""
    quoted = quote(filename)
    if quoted != filename:
        return f"attachment; filename*=utf-8''{quoted}"
    return f'attachment; filename="{filename}"'


@router.get("/runs/{run_id}/annotated")
async def annotated_run(
    run_id: int,
    format: str,
    style: str = "black",
    level: str | None = None,
    hide: str | None = None,
):
    """Every page with this run's boxes drawn on it, as a ZIP or a PDF. Only the
    boxes at ``level`` (default: the run's coarsest) whose kind is not hidden."""
    run = history.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    if format not in ANNOTATED_FORMATS:
        raise HTTPException(status_code=400, detail="Unknown format.")
    if style not in STYLES:
        raise HTTPException(status_code=400, detail="Unknown style.")
    if level is not None and level not in BOX_LEVELS:
        raise HTTPException(status_code=400, detail="Unknown level.")
    _, path = stored_copy(run["document_id"])

    if level is None:
        level = next((name for name in BOX_LEVELS if name in run["box_levels"]), None)
    hidden = {kind.strip() for kind in (hide or "").split(",") if kind.strip()}
    boxes = [box for box in run["boxes"] if box["level"] == level and box["kind"] not in hidden]

    media_type, build = ANNOTATED_FORMATS[format]
    content = await _render(partial(build, boxes=boxes, style=style), path)
    filename = f"{Path(run['filename']).stem}-{run['parser_id']}-bbox.{format}"
    return Response(content=content, media_type=media_type, headers={"Content-Disposition": _attachment(filename)})


AGREEMENT_RUNS = "Pass 2 to 4 different run ids, like runs=12,13."


def _run_ids(runs: str) -> list[int]:
    try:
        ids = [int(part) for part in runs.split(",")]
    except ValueError:
        raise HTTPException(status_code=400, detail=AGREEMENT_RUNS) from None
    if not 2 <= len(ids) <= 4 or len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail=AGREEMENT_RUNS)
    return ids


@router.get("/agreement")
def agreement(runs: str = ""):
    """Where 2-4 saved runs of one document read the same text (see backend.agreement)."""
    loaded = []
    for run_id in _run_ids(runs):
        run = history.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found.")
        loaded.append(run)
    if len({run["document_id"] for run in loaded}) > 1:
        raise HTTPException(status_code=400, detail="These runs are of different documents.")
    return {"document_id": loaded[0]["document_id"], **compare_runs(loaded)}


@router.get("/documents")
def list_documents(q: str | None = None, format: str | None = None):
    deploy.forget_old_documents()
    documents, total_bytes = history.list_documents(q=q, format=format)
    return {"documents": documents, "total_bytes": total_bytes}


@router.get("/documents/{document_id}")
def get_document(document_id: str):
    document = history.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=DOCUMENT_NOT_FOUND)
    return document


def stored_copy(document_id: str) -> tuple[dict, Path]:
    """The document row and its stored file, or the matching 404."""
    document = history.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=DOCUMENT_NOT_FOUND)
    path = history.document_path(document_id)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail=MISSING_COPY)
    return document, path


@router.get("/documents/{document_id}/recommendation")
def document_recommendation(document_id: str):
    rec = recommendation_for(document_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=DOCUMENT_NOT_FOUND)
    return rec


def _first_page(document_id: str, extension: str, winner: dict | None):
    """Page 1 of the stored copy with the winner's regions coloured, or None."""
    path = history.document_path(document_id)
    if path is None or not path.is_file() or extension.lower() not in PAGEABLE_EXTENSIONS:
        return None
    try:
        page = next(iter(iter_page_images(path, 1, LONG_SIDE_PX)), None)
    except Exception:
        return None
    if page is None or winner is None:
        return page
    statuses = {region["box_index"]: region["status"] for region in winner["regions"]}
    indexes = [index for index in sorted(statuses) if winner["boxes"][index]["page"] == 1]
    return draw_agreement(page, [winner["boxes"][index] for index in indexes],
                          {position: statuses[index] for position, index in enumerate(indexes)})


def _report(document_id: str) -> tuple[bytes, str]:
    inputs = report_inputs(document_id)
    if inputs is None:
        raise HTTPException(status_code=404, detail=DOCUMENT_NOT_FOUND)
    rec, winner = inputs
    image = _first_page(document_id, Path(rec["filename"]).suffix, winner)
    return build_report(rec, image, date.today().isoformat()), f"{Path(rec['filename']).stem}-parsebench-report.pdf"


@router.get("/documents/{document_id}/report.pdf")
async def document_report(document_id: str):
    content, filename = await run_in_threadpool(_report, document_id)
    return Response(content=content, media_type="application/pdf",
                    headers={"Content-Disposition": _attachment(filename)})


@router.get("/documents/{document_id}/file")
def document_file(document_id: str):
    document, path = stored_copy(document_id)
    return FileResponse(path, filename=document["filename"])


async def _render(function, path: Path):
    try:
        return await run_in_threadpool(function, path)
    except UnsupportedPagesFormat:
        raise HTTPException(status_code=415, detail=UNSUPPORTED_MESSAGE) from None
    except Exception as exc:
        message = str(exc).replace(str(path), "[stored document]")
        raise HTTPException(status_code=422, detail=f"Could not render this file: {message[:300]}") from None


@router.get("/documents/{document_id}/pages")
async def document_pages(document_id: str):
    _, path = stored_copy(document_id)
    return await _render(render_pages, path)


@router.get("/documents/{document_id}/thumbnail")
async def document_thumbnail(document_id: str):
    _, path = stored_copy(document_id)
    return Response(content=await _render(render_thumbnail, path), media_type="image/jpeg")


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str):
    if not history.delete_document(document_id):
        raise HTTPException(status_code=404, detail=DOCUMENT_NOT_FOUND)
    return Response(status_code=204)


@router.get("/samples")
def list_samples():
    return {"samples": samples.list_samples()}


@router.get("/samples/file")
def sample_file(path: str):
    try:
        resolved = samples.sample_path(path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return FileResponse(resolved, filename=resolved.name)
