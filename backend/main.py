import importlib.util
import logging
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from backend import deploy, history, library_api, parser_runs
from backend.benchmark_metrics import get_benchmark_summary
from backend.boxes import levels_of
from backend.pages import PAGEABLE_EXTENSIONS, UNSUPPORTED_MESSAGE, UnsupportedPagesFormat, render_pages

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
app = FastAPI(
    title="Document Parser Benchmark API",
    description="Upload documents and benchmark parser output, bounding boxes and latency.",
    version="0.3.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def require_password(request: Request, call_next):
    """With PARSEBENCH_PASSWORD set, everything but the health check needs it."""
    expected = deploy.password()
    if (expected and request.method != "OPTIONS" and request.url.path != deploy.HEALTH_PATH
            and not deploy.password_ok(request.headers.get("authorization"), expected)):
        return PlainTextResponse("Password required.", status_code=401,
                                 headers={"WWW-Authenticate": 'Basic realm="ParseBench"'})
    return await call_next(request)


app.include_router(library_api.router)


MAX_FILE_BYTES = 20 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024

# These are the initial formats accepted by the application.
# Actual support can vary by parser version and document content.
PARSERS = [
    {
        "id": "liteparse",
        "box_levels": ["block", "line", "word"],
        "required_env": [],
        "module": "liteparse",
        "name": "LiteParse",
        "type": "local",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp",
        ],
    },
    {
        "id": "docling",
        "box_levels": ["block"],
        "required_env": [],
        "module": "docling",
        "name": "Docling",
        "type": "local",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".html",
        ],
    },
    {
        "id": "llamaparse",
        "box_levels": ["block"],
        "required_env": ["LLAMA_CLOUD_API_KEY"],
        "module": "llama_cloud",
        "name": "LlamaParse",
        "type": "cloud",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff",
        ],
    },
    {
        "id": "azure",
        "box_levels": ["block", "line", "word"],
        "required_env": ["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "AZURE_DOCUMENT_INTELLIGENCE_KEY"],
        "module": "azure.ai.documentintelligence",
        "name": "Azure Document Intelligence",
        "type": "cloud",
        "supported_formats": [
            ".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff",
        ],
    },
]

PARSER_BY_ID = {parser["id"]: parser for parser in PARSERS}


@app.get("/")
def root():
    """The app itself when a built frontend is configured; otherwise a pointer to the API."""
    index = deploy.frontend_file("index.html")
    if index is not None:
        return FileResponse(index)
    return {
        "message": "Document Parser Benchmark API",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "document-parser-api"}


@app.get("/api/config")
def site_config():
    """Whether this server is a public demo, and how long it keeps documents."""
    return deploy.config()


@app.get("/api/benchmark/summary")
def benchmark_summary():
    return get_benchmark_summary()


EMPTY_STATS = {
    "runs": 0,
    "successes": 0,
    "failures": 0,
    "median_warm_latency_seconds": None,
    "last_run_at": None,
}


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):  # a missing parent package raises
        return False


@app.get("/api/parsers")
def list_parsers():
    """Parsers with readiness and stats. Only variable *names* are returned,
    never their values."""
    stats = history.parser_stats()
    parsers = []
    for parser in PARSERS:
        missing_env = [name for name in parser["required_env"] if not os.environ.get(name)]
        parsers.append({
            "id": parser["id"],
            "name": parser["name"],
            "type": parser["type"],
            "supported_formats": parser["supported_formats"],
            "box_levels": parser["box_levels"],
            "missing_env": missing_env,
            "configured": not missing_env and _importable(parser["module"]),
            "stats": stats.get(parser["id"], dict(EMPTY_STATS)),
        })
    return {"parsers": parsers}


async def save_upload(file: UploadFile, extension: str) -> tuple[Path, int]:
    """Stream an upload to a temporary file with a hard size limit.

    Returns (path, size). The caller deletes the file. On any error the
    partial file is deleted here and the error is re-raised.
    """
    total_bytes = 0
    with tempfile.NamedTemporaryFile(
        prefix="document_upload_",
        suffix=extension,
        delete=False,
    ) as temp_file:
        temp_path = Path(temp_file.name)
        try:
            while True:
                chunk = await file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > MAX_FILE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds the 20 MB upload limit.",
                    )

                temp_file.write(chunk)

            if total_bytes == 0:
                raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        except BaseException:
            temp_file.close()
            temp_path.unlink(missing_ok=True)
            raise

    return temp_path, total_bytes


def _upload_name(file: UploadFile) -> tuple[str, str]:
    filename = Path(file.filename or "upload").name
    return filename, Path(filename).suffix.lower()


logger = logging.getLogger(__name__)


def _save_run(
    temp_path: Path,
    filename: str,
    extension: str,
    parser_id: str,
    *,
    status: str,
    error: str | None,
    latency_seconds: float | None,
    output: dict | None,
    boxes: list,
    boxes_note: str | None,
) -> tuple[int | None, str | None]:
    """Save the document and this run. Returns (run_id, document_id).

    Never raises: a storage problem must not cost the user a parse result
    (possibly a paid cloud one), so failures are logged and (None, None)
    is returned.
    """
    try:
        document_id = history.store_document(temp_path, filename, extension)
        run_id = history.record_run(
            document_id,
            filename,
            parser_id,
            PARSER_BY_ID[parser_id]["name"],
            status=status,
            error=error,
            latency_seconds=latency_seconds,
            cold_start=bool(output and output["cold_start"]),
            markdown=output["markdown"] if output else "",
            boxes=boxes,
            boxes_note=boxes_note,
            table_count=output["table_count"] if output else None,
        )
        return run_id, document_id
    except Exception:
        logger.exception("Could not save the %s run of %s to history", parser_id, filename)
        return None, None


@app.post("/api/parse/{parser_id}")
async def parse_document(
    parser_id: str,
    file: UploadFile = File(...),
):
    parser = PARSER_BY_ID.get(parser_id)

    if parser is None:
        raise HTTPException(status_code=404, detail="Unknown parser.")

    filename, extension = _upload_name(file)

    if not extension or extension not in parser["supported_formats"]:
        raise HTTPException(
            status_code=415,
            detail=(
                f"{parser['name']} is not configured to accept "
                f"the {extension or 'unknown'} file format."
            ),
        )

    temp_path = None
    await run_in_threadpool(deploy.forget_old_documents)

    try:
        temp_path, total_bytes = await save_upload(file, extension)

        try:
            output, elapsed_seconds = await run_in_threadpool(
                parser_runs.run_parser, parser_id, temp_path
            )
        except HTTPException:
            raise
        except Exception as exc:
            if isinstance(exc, parser_runs.ParserTimeout):
                status, status_code, detail = "timeout", 504, str(exc)
            else:
                # Return a useful error without exposing server paths or secrets.
                message = str(exc).replace(str(temp_path), "[temporary upload]")
                status, status_code, detail = "failed", 502, f"{type(exc).__name__}: {message[:800]}"
            run_id, _ = await run_in_threadpool(
                _save_run, temp_path, filename, extension, parser_id,
                status=status, error=detail, latency_seconds=None,
                output=None, boxes=[], boxes_note=None,
            )
            return JSONResponse(status_code=status_code, content={"detail": detail, "run_id": run_id})

        markdown = output["markdown"]
        output_bytes = len(markdown.encode("utf-8"))

        if extension in PAGEABLE_EXTENSIONS:
            boxes = output["boxes"]
            boxes_note = output["boxes_note"]
        else:
            boxes = []
            boxes_note = UNSUPPORTED_MESSAGE

        latency_seconds = round(elapsed_seconds, 4)
        # A parser that stopped at the time limit but kept the pages it
        # finished is "partial"; its note travels in the error field.
        partial_note = output.get("partial_note")
        status = "partial" if partial_note else "success"
        run_id, document_id = await run_in_threadpool(
            _save_run, temp_path, filename, extension, parser_id,
            status=status, error=partial_note, latency_seconds=latency_seconds,
            output=output, boxes=boxes, boxes_note=boxes_note,
        )

        return {
            "status": status,
            "error": partial_note,
            "parser_id": parser_id,
            "parser_name": parser["name"],
            "filename": filename,
            "format": extension,
            "input_bytes": total_bytes,
            "latency_seconds": latency_seconds,
            "output_bytes": output_bytes,
            "output_characters": len(markdown),
            "output_markdown": markdown,
            "metrics_note": (
                "Latency measures parser execution, including cloud API "
                "upload and response time where applicable. It excludes "
                "the initial browser upload to this API and time spent "
                "waiting for another local parser to finish."
            ),
            "boxes": boxes,
            "box_levels": levels_of(boxes),
            "boxes_note": boxes_note,
            "table_count": output["table_count"],
            "cold_start": output["cold_start"],
            "run_id": run_id,
            "document_id": document_id,
        }

    finally:
        await file.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


@app.post("/api/pages")
async def document_pages(file: UploadFile = File(...)):
    """Render the uploaded PDF or image to page images for the box viewer."""
    _, extension = _upload_name(file)
    temp_path = None

    try:
        if extension not in PAGEABLE_EXTENSIONS:
            raise HTTPException(status_code=415, detail=UNSUPPORTED_MESSAGE)

        temp_path, _ = await save_upload(file, extension)

        try:
            return await run_in_threadpool(render_pages, temp_path)
        except UnsupportedPagesFormat:
            raise HTTPException(status_code=415, detail=UNSUPPORTED_MESSAGE)
        except Exception as exc:
            message = str(exc).replace(str(temp_path), "[temporary upload]")
            raise HTTPException(
                status_code=422,
                detail=f"Could not render this file: {message[:300]}",
            ) from None

    finally:
        await file.close()
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


# Registered last, so every API route above wins.
@app.get("/{path:path}", include_in_schema=False)
def frontend_files(path: str):
    """Files of the built frontend (PARSEBENCH_FRONTEND_DIR), never anything outside it."""
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404)
    found = deploy.frontend_file(path)
    if found is None:
        raise HTTPException(status_code=404)
    return FileResponse(found)
