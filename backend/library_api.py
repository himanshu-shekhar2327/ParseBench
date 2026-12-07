"""Endpoints for saved runs and documents (Runs history and Documents pages).

Everything here reads from backend.history; nothing here runs a parser.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from backend import history, samples
from backend.pages import UNSUPPORTED_MESSAGE, UnsupportedPagesFormat, render_pages, render_thumbnail

router = APIRouter(prefix="/api")

RUN_NOT_FOUND = "Run not found."
DOCUMENT_NOT_FOUND = "Document not found."
MISSING_COPY = "The stored copy of this document is missing."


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


@router.get("/documents")
def list_documents(q: str | None = None, format: str | None = None):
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
