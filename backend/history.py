"""Saved runs and documents, in a small SQLite database.

Every parse made through the app is recorded here, with one copy of its
document. Documents are identified by the SHA-256 of their bytes, so the same
file is stored once however many times it is run. Run outputs (Markdown and
boxes) live in their own gzip-compressed table so listing runs stays fast.

The data folder is ``data/`` at the repo root, or ``PARSEBENCH_DATA_DIR``
(a relative path is resolved from the repo root).
"""

from __future__ import annotations

import contextlib
import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import sqlite3
import statistics
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from backend.boxes import finest_level_count, levels_of

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SUMMARY_KEYS = (
    "id", "created_at", "document_id", "filename", "extension", "parser_id", "parser_name",
    "status", "error", "latency_seconds", "cold_start", "output_characters", "table_count",
    "box_count", "box_level",
)
SORT_COLUMNS = {
    "created_at": "runs.created_at",
    "latency": "runs.latency_seconds",
    "boxes": "runs.box_count",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    extension TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    page_count INTEGER,
    created_at TEXT NOT NULL,
    last_run_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    parser_id TEXT NOT NULL,
    parser_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    latency_seconds REAL,
    cold_start INTEGER NOT NULL,
    output_characters INTEGER NOT NULL,
    output_bytes INTEGER NOT NULL,
    table_count INTEGER,
    box_count INTEGER NOT NULL,
    box_level TEXT,
    box_levels TEXT NOT NULL,
    boxes_note TEXT
);
CREATE TABLE IF NOT EXISTS run_outputs (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    markdown_gz BLOB NOT NULL,
    boxes_gz BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_document ON runs(document_id);
CREATE INDEX IF NOT EXISTS runs_parser ON runs(parser_id);
CREATE INDEX IF NOT EXISTS runs_created ON runs(created_at);
"""

_write_lock = threading.Lock()
_ready: set[Path] = set()
_ready_lock = threading.Lock()


def data_dir() -> Path:
    configured = os.environ.get("PARSEBENCH_DATA_DIR")
    folder = Path(configured) if configured else PROJECT_ROOT / "data"
    if not folder.is_absolute():
        folder = PROJECT_ROOT / folder
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _documents_dir() -> Path:
    folder = data_dir() / "documents"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextlib.contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    path = data_dir() / "parsebench.db"
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with _ready_lock:
            if path not in _ready:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.executescript(_SCHEMA)
                _ready.add(path)
        yield connection
        connection.commit()
    finally:
        connection.close()


def _page_count(path: Path, extension: str) -> int | None:
    if extension == ".pdf":
        try:
            import pypdfium2 as pdfium

            document = pdfium.PdfDocument(str(path))
            try:
                return len(document)
            finally:
                document.close()
        except Exception:  # noqa: BLE001 - an unreadable PDF just has no page count
            return None
    if extension in IMAGE_EXTENSIONS:
        return 1
    return None


def _stored_path(document_id: str, extension: str) -> Path:
    return _documents_dir() / f"{document_id}{extension}"


def store_document(path: Path, filename: str, extension: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    document_id = digest.hexdigest()
    stored = _stored_path(document_id, extension)
    partial: Path | None = None
    if not stored.exists():
        # Copy outside the lock (it can take a moment) to a name unique to this
        # call: two saves of the same new document (Compare) must never share
        # a temp file.
        handle, name = tempfile.mkstemp(dir=stored.parent, prefix=f"{document_id}.", suffix=".part")
        os.close(handle)
        partial = Path(name)
        shutil.copyfile(path, partial)

    try:
        now = _now()
        with _write_lock:
            # Checked again under the lock: another save may have stored it meanwhile.
            if partial is not None and not stored.exists():
                os.replace(partial, stored)
                partial = None
            with _connect() as db:
                updated = db.execute(
                    "UPDATE documents SET filename = ?, last_run_at = ? WHERE id = ?",
                    (filename, now, document_id),
                ).rowcount
                if not updated:
                    db.execute(
                        "INSERT INTO documents (id, filename, extension, size_bytes, page_count, created_at, last_run_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (document_id, filename, extension, stored.stat().st_size,
                         _page_count(stored, extension), now, now),
                    )
    finally:
        if partial is not None:  # someone else stored it first, or the save failed
            partial.unlink(missing_ok=True)
    return document_id


def record_run(document_id: str, filename: str, parser_id: str, parser_name: str, *,
               status: str, error: str | None, latency_seconds: float | None, cold_start: bool,
               markdown: str, boxes: list[dict], boxes_note: str | None,
               table_count: int | None) -> int:
    box_level, box_count = finest_level_count(boxes)
    with _write_lock, _connect() as db:
        cursor = db.execute(
            "INSERT INTO runs (document_id, filename, parser_id, parser_name, created_at, status, error,"
            " latency_seconds, cold_start, output_characters, output_bytes, table_count, box_count,"
            " box_level, box_levels, boxes_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (document_id, filename, parser_id, parser_name, _now(), status, error, latency_seconds,
             int(cold_start), len(markdown), len(markdown.encode("utf-8")), table_count, box_count,
             box_level, json.dumps(levels_of(boxes)), boxes_note),
        )
        run_id = cursor.lastrowid
        db.execute(
            "INSERT INTO run_outputs (run_id, markdown_gz, boxes_gz) VALUES (?, ?, ?)",
            (run_id, gzip.compress(markdown.encode("utf-8")),
             gzip.compress(json.dumps(boxes).encode("utf-8"))),
        )
    return run_id


_SUMMARY_SELECT = (
    "SELECT runs.id, runs.created_at, runs.document_id, runs.filename, documents.extension,"
    " runs.parser_id, runs.parser_name, runs.status, runs.error, runs.latency_seconds,"
    " runs.cold_start, runs.output_characters, runs.table_count, runs.box_count, runs.box_level"
    " FROM runs JOIN documents ON documents.id = runs.document_id"
)


def _summary(row: sqlite3.Row) -> dict:
    summary = {key: row[key] for key in SUMMARY_KEYS}
    summary["cold_start"] = bool(summary["cold_start"])
    return summary


def _where(q, parser, status, document) -> tuple[str, list]:
    clauses, params = [], []
    if q:
        clauses.append("LOWER(runs.filename) LIKE ? ESCAPE '\\'")
        escaped = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")
    for column, value in (("runs.parser_id", parser), ("runs.status", status), ("runs.document_id", document)):
        if value:
            clauses.append(f"{column} = ?")
            params.append(value)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def _order(sort: str, order: str) -> str:
    if sort not in SORT_COLUMNS or order not in ("asc", "desc"):
        raise ValueError("Unknown sort.")
    direction = order.upper()
    return f" ORDER BY {SORT_COLUMNS[sort]} {direction}, runs.id {direction}"


def list_runs(*, q: str | None = None, parser: str | None = None, status: str | None = None,
              document: str | None = None, sort: str = "created_at", order: str = "desc",
              limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    order_by = _order(sort, order)
    where, params = _where(q, parser, status, document)
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with _connect() as db:
        total = db.execute(
            f"SELECT COUNT(*) FROM runs JOIN documents ON documents.id = runs.document_id{where}", params
        ).fetchone()[0]
        rows = db.execute(f"{_SUMMARY_SELECT}{where}{order_by} LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
    return [_summary(row) for row in rows], total


def get_run(run_id: int) -> dict | None:
    with _connect() as db:
        row = db.execute(
            "SELECT runs.id, runs.created_at, runs.document_id, runs.filename, documents.extension,"
            " runs.parser_id, runs.parser_name, runs.status, runs.error, runs.latency_seconds,"
            " runs.cold_start, runs.output_characters, runs.table_count, runs.box_count, runs.box_level,"
            " runs.output_bytes, runs.box_levels, runs.boxes_note, documents.size_bytes,"
            " run_outputs.markdown_gz, run_outputs.boxes_gz"
            " FROM runs JOIN documents ON documents.id = runs.document_id"
            " JOIN run_outputs ON run_outputs.run_id = runs.id WHERE runs.id = ?",
            (run_id,),
        ).fetchone()
    if row is None:
        return None
    run = _summary(row)
    run.update({
        "run_id": run["id"],
        "format": run["extension"],
        "input_bytes": row["size_bytes"],
        "output_bytes": row["output_bytes"],
        "output_markdown": gzip.decompress(row["markdown_gz"]).decode("utf-8"),
        "boxes": json.loads(gzip.decompress(row["boxes_gz"])),
        "box_levels": json.loads(row["box_levels"]),
        "boxes_note": row["boxes_note"],
    })
    return run


def _remove_document(db: sqlite3.Connection, document_id: str) -> bool:
    row = db.execute("SELECT extension FROM documents WHERE id = ?", (document_id,)).fetchone()
    if row is None:
        return False
    db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    _stored_path(document_id, row["extension"]).unlink(missing_ok=True)
    return True


def delete_run(run_id: int) -> bool:
    with _write_lock, _connect() as db:
        row = db.execute("SELECT document_id FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return False
        db.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        remaining = db.execute("SELECT COUNT(*) FROM runs WHERE document_id = ?", (row["document_id"],)).fetchone()[0]
        if remaining == 0:
            _remove_document(db, row["document_id"])
    return True


_DOCUMENT_SELECT = (
    "SELECT documents.*, COUNT(runs.id) AS run_count, GROUP_CONCAT(DISTINCT runs.parser_id) AS parser_list"
    " FROM documents LEFT JOIN runs ON runs.document_id = documents.id"
)


def _document(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "extension": row["extension"],
        "size_bytes": row["size_bytes"],
        "page_count": row["page_count"],
        "created_at": row["created_at"],
        "last_run_at": row["last_run_at"],
        "run_count": row["run_count"],
        "parser_ids": sorted(row["parser_list"].split(",")) if row["parser_list"] else [],
    }


def list_documents(*, q: str | None = None, format: str | None = None) -> tuple[list[dict], int]:
    clauses, params = [], []
    if q:
        clauses.append("LOWER(documents.filename) LIKE ?")
        params.append(f"%{q.lower()}%")
    if format:
        clauses.append("documents.extension = ?")
        params.append(format)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with _connect() as db:
        rows = db.execute(
            f"{_DOCUMENT_SELECT}{where} GROUP BY documents.id ORDER BY documents.last_run_at DESC, documents.id",
            params,
        ).fetchall()
        total_bytes = db.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM documents").fetchone()[0]
    return [_document(row) for row in rows], total_bytes


def get_document(document_id: str) -> dict | None:
    with _connect() as db:
        row = db.execute(f"{_DOCUMENT_SELECT} WHERE documents.id = ? GROUP BY documents.id", (document_id,)).fetchone()
        if row is None:
            return None
        runs = db.execute(
            f"{_SUMMARY_SELECT} WHERE runs.document_id = ? ORDER BY runs.created_at DESC, runs.id DESC",
            (document_id,),
        ).fetchall()
    document = _document(row)
    document["runs"] = [_summary(run) for run in runs]
    return document


def document_path(document_id: str) -> Path | None:
    with _connect() as db:
        row = db.execute("SELECT extension FROM documents WHERE id = ?", (document_id,)).fetchone()
    return None if row is None else _stored_path(document_id, row["extension"])


def delete_document(document_id: str) -> bool:
    with _write_lock, _connect() as db:
        return _remove_document(db, document_id)


def delete_documents_older_than(hours: float) -> int:
    """Delete documents, with their runs and stored copies, last run more than
    `hours` ago. Returns how many were deleted."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    with _write_lock, _connect() as db:
        old = [row["id"] for row in db.execute("SELECT id FROM documents WHERE last_run_at < ?", (cutoff,))]
        for document_id in old:
            _remove_document(db, document_id)
    return len(old)


def parser_stats() -> dict[str, dict]:
    with _connect() as db:
        rows = db.execute(
            "SELECT parser_id, status, latency_seconds, cold_start, created_at FROM runs"
        ).fetchall()
    stats: dict[str, dict] = {}
    warm: dict[str, list[float]] = {}
    for row in rows:
        entry = stats.setdefault(row["parser_id"], {
            "runs": 0, "successes": 0, "failures": 0,
            "median_warm_latency_seconds": None, "last_run_at": None,
        })
        entry["runs"] += 1
        if row["status"] == "success":
            entry["successes"] += 1
            if not row["cold_start"] and row["latency_seconds"] is not None:
                warm.setdefault(row["parser_id"], []).append(row["latency_seconds"])
        else:
            entry["failures"] += 1
        if entry["last_run_at"] is None or row["created_at"] > entry["last_run_at"]:
            entry["last_run_at"] = row["created_at"]
    for parser_id, latencies in warm.items():
        stats[parser_id]["median_warm_latency_seconds"] = round(statistics.median(latencies), 4)
    return stats


def runs_csv(*, q: str | None = None, parser: str | None = None, status: str | None = None,
             document: str | None = None, sort: str = "created_at", order: str = "desc") -> str:
    order_by = _order(sort, order)
    where, params = _where(q, parser, status, document)
    with _connect() as db:
        rows = db.execute(f"{_SUMMARY_SELECT}{where}{order_by}", params).fetchall()
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SUMMARY_KEYS)
    for row in rows:
        summary = _summary(row)
        writer.writerow([summary[key] for key in SUMMARY_KEYS])
    return buffer.getvalue()
