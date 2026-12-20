"""Settings for running ParseBench as a shared website, such as a Hugging Face Space.

All of them are off unless an environment variable turns them on, so running
on your own computer is unchanged:

- ``PARSEBENCH_FRONTEND_DIR``: a built frontend (``frontend/dist``) for the
  backend to serve at its own address, so one server hosts the whole app.
- ``PARSEBENCH_PASSWORD``: when set, every request except the health check
  needs this password (HTTP Basic; any user name).
- ``PARSEBENCH_PUBLIC_DEMO``: when ``1``/``true``/``yes``, documents are deleted
  ``PARSEBENCH_KEEP_HOURS`` hours (default 24) after their last run, and the
  app warns visitors that what they upload is visible to others.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import os
from pathlib import Path

from backend import history

DEFAULT_KEEP_HOURS = 24
HEALTH_PATH = "/api/health"


def frontend_dir() -> Path | None:
    """The built frontend folder, if one is configured and has an index.html."""
    configured = os.environ.get("PARSEBENCH_FRONTEND_DIR")
    if not configured:
        return None
    folder = Path(configured).resolve()
    return folder if (folder / "index.html").is_file() else None


def frontend_file(path: str) -> Path | None:
    """The file at `path` inside the built frontend, or None. Never a file outside it."""
    folder = frontend_dir()
    if folder is None:
        return None
    try:
        candidate = (folder / path).resolve()
        if candidate != folder and folder not in candidate.parents:
            return None
        if candidate.is_dir():
            candidate = candidate / "index.html"
        return candidate if candidate.is_file() else None
    except (OSError, ValueError):  # a path no file can have, such as one with a null byte
        return None


def password() -> str | None:
    return os.environ.get("PARSEBENCH_PASSWORD") or None


def password_ok(authorization: str | None, expected: str) -> bool:
    """Whether an Authorization header carries `expected` as its Basic password."""
    scheme, _, encoded = (authorization or "").partition(" ")
    if scheme.lower() != "basic" or not encoded:
        return False
    try:
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return False
    _, _, given = decoded.partition(":")
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def public_demo() -> bool:
    return os.environ.get("PARSEBENCH_PUBLIC_DEMO", "").strip().lower() in ("1", "true", "yes")


def keep_hours() -> int | None:
    """How long a public demo keeps documents after their last run; None when not a demo."""
    if not public_demo():
        return None
    try:
        hours = int(os.environ.get("PARSEBENCH_KEEP_HOURS", ""))
    except ValueError:
        return DEFAULT_KEEP_HOURS
    return hours if hours > 0 else DEFAULT_KEEP_HOURS


def config() -> dict:
    """What the frontend needs to know about how this server is run."""
    return {"public_demo": public_demo(), "keep_hours": keep_hours()}


def forget_old_documents() -> int:
    """In a public demo, delete documents older than the keep time. Returns how many."""
    hours = keep_hours()
    return 0 if hours is None else history.delete_documents_older_than(hours)
