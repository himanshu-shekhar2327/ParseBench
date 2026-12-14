"""Sample documents from the local documents/ folder (arXiv PDFs and the
synthetic invoices), so a demo needs no upload.

The folder is git-ignored and local; categories come from the batch
benchmark manifest when a file is listed there.
"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from backend import history

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = PROJECT_ROOT / "documents"
MANIFEST = PROJECT_ROOT / "results" / "benchmark_manifest.csv"
NOT_A_SAMPLE = "Not a sample document."


def _supported_extensions() -> set[str]:
    # Imported here: backend.main imports this module through library_api.
    from backend.main import PARSERS

    return {extension for parser in PARSERS for extension in parser["supported_formats"]}


def _categories() -> dict[str, str]:
    try:
        with open(MANIFEST, newline="", encoding="utf-8") as handle:
            return {row["relative_path"]: row["category"] for row in csv.DictReader(handle)}
    except (OSError, KeyError):
        return {}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def list_samples() -> list[dict]:
    if not SAMPLES_DIR.is_dir():
        return []
    supported = _supported_extensions()
    categories = _categories()
    samples = []
    for path in sorted(SAMPLES_DIR.rglob("*")):
        extension = path.suffix.lower()
        if not path.is_file() or extension not in supported:
            continue
        relative = path.relative_to(SAMPLES_DIR).as_posix()
        document_id = _sha256(path)
        samples.append({
            "path": relative,
            "filename": path.name,
            "extension": extension,
            "size_bytes": path.stat().st_size,
            "category": categories.get(relative),
            "document_id": document_id,
            "in_library": history.get_document(document_id) is not None,
        })
    return samples


def sample_path(relative: str) -> Path:
    base = SAMPLES_DIR.resolve()
    resolved = (base / relative).resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise ValueError(NOT_A_SAMPLE)
    return resolved
