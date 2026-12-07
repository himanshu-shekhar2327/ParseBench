import subprocess
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from backend import parser_runs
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
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


MAX_FILE_BYTES = 20 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024

# These are the initial formats accepted by the application.
# Actual support can vary by parser version and document content.
PARSERS = [
    {
        "id": "liteparse",
        "name": "LiteParse",
        "type": "local",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp",
        ],
    },
    {
        "id": "docling",
        "name": "Docling",
        "type": "local",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".html",
        ],
    },
    {
        "id": "llamaparse",
        "name": "LlamaParse",
        "type": "cloud",
        "supported_formats": [
            ".pdf", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".tif", ".tiff",
        ],
    },
    {
        "id": "azure",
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
    return {
        "message": "Document Parser Benchmark API",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "document-parser-api"}


@app.get("/api/benchmark/summary")
def benchmark_summary():
    return get_benchmark_summary()


@app.get("/api/parsers")
def list_parsers():
    return {"parsers": PARSERS}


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

    try:
        temp_path, total_bytes = await save_upload(file, extension)

        try:
            output, elapsed_seconds = await run_in_threadpool(
                parser_runs.run_parser, parser_id, temp_path
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(
                status_code=504,
                detail="Parser timed out while processing the document.",
            )
        except HTTPException:
            raise
        except Exception as exc:
            # Return a useful error without exposing server paths or secrets.
            message = str(exc).replace(str(temp_path), "[temporary upload]")
            raise HTTPException(
                status_code=502,
                detail=f"{type(exc).__name__}: {message[:800]}",
            ) from None

        markdown = output["markdown"]
        output_bytes = len(markdown.encode("utf-8"))

        if extension in PAGEABLE_EXTENSIONS:
            boxes = output["boxes"]
            boxes_note = output["boxes_note"]
        else:
            boxes = []
            boxes_note = UNSUPPORTED_MESSAGE

        return {
            "status": "success",
            "parser_id": parser_id,
            "parser_name": parser["name"],
            "filename": filename,
            "format": extension,
            "input_bytes": total_bytes,
            "latency_seconds": round(elapsed_seconds, 4),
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
