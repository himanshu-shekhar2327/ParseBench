"""Where parsers read the same text, and where they don't.

Compares saved runs of one document place by place: for each region of a run
(its coarsest boxes, normally blocks), gather every other run's text from the
same area of the page and compare the words and numbers. Also scores each run
by how much of its text the others found, page by page.

Agreement is not accuracy: parsers can agree on the same wrong text. Every
result carries NOTE to say so.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from typing import Iterable

from backend.boxes import MAX_TEXT_CHARS, OLD_MAX_TEXT_CHARS, levels_of

NOTE = "Agreement means the parsers read the same text, not that the text is right."

AGREE_COVERAGE = 0.9
DISAGREE_COVERAGE = 0.6
MIN_TOKENS = 2
READING_CHARS = 300
COMPARABLE_STATUSES = ("success", "partial")
NOT_RUN_REASONS = {"failed": "This run failed.", "timeout": "This run timed out."}

_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[^\W\d_]+")


def _number(raw: str) -> str:
    """4,520.00 → 4520; 1.50 → 1.5. Formatting alone never makes numbers differ."""
    value = raw.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".") or "0"
    return value


def tokens(text: str) -> list[str]:
    """Lowercase words and normalised numbers; punctuation and currency signs dropped."""
    normalised = unicodedata.normalize("NFKC", text or "").lower()
    return [_number(t) if t[0].isdigit() else t for t in _TOKEN.findall(normalised)]


def _is_number(token: str) -> bool:
    return token[0].isdigit()


class _Unit:
    """One box used as a piece of text: its rectangle, area and tokens."""

    __slots__ = ("x0", "y0", "x1", "y1", "area", "text", "tokens")

    def __init__(self, box: dict):
        self.x0, self.y0, self.x1, self.y1 = box["x0"], box["y0"], box["x1"], box["y1"]
        self.area = max((self.x1 - self.x0) * (self.y1 - self.y0), 0.0)
        self.text = box.get("text") or ""
        self.tokens = tokens(self.text)


class _Page:
    """A run's units on one page, sorted by top edge for quick lookup."""

    def __init__(self, units: list[_Unit]):
        self.units = sorted(units, key=lambda u: u.y0)
        self.tops = [u.y0 for u in self.units]
        self.tallest = max((u.y1 - u.y0 for u in self.units), default=0.0)
        self.tokens = Counter(t for u in self.units for t in u.tokens)

    def inside(self, region: _Unit) -> list[_Unit]:
        """Units that belong to the region: at least half of the unit is in it,
        or (for a unit bigger than the region) at least half of the region."""
        start = bisect_left(self.tops, region.y0 - self.tallest)
        end = bisect_left(self.tops, region.y1)
        found = []
        for unit in self.units[start:end]:
            width = min(unit.x1, region.x1) - max(unit.x0, region.x0)
            height = min(unit.y1, region.y1) - max(unit.y0, region.y0)
            if width <= 0 or height <= 0:
                continue
            overlap = width * height
            if overlap >= 0.5 * unit.area or overlap >= 0.5 * region.area:
                found.append(unit)
        return found


class _Run:
    def __init__(self, run: dict):
        self.id = run["id"]
        self.parser_id = run.get("parser_id")
        self.status = run.get("status")
        self.boxes = run.get("boxes") or []
        levels = levels_of(self.boxes)
        self.region_level = levels[0] if levels else None
        self.unit_level = levels[-1] if levels else None
        self.pages_covered = {box["page"] for box in self.boxes}
        self.truncated = self.unit_level == "block" and any(
            len(box.get("text") or "") in (OLD_MAX_TEXT_CHARS, MAX_TEXT_CHARS)
            for box in self.boxes if box.get("level") == "block"
        )
        units: dict[int, list[_Unit]] = {}
        for box in self.boxes:
            if box.get("level") == self.unit_level:
                units.setdefault(box["page"], []).append(_Unit(box))
        self.pages = {page: _Page(found) for page, found in units.items()}

    def page(self, number: int) -> _Page:
        return self.pages.get(number) or _Page([])


def _reading(units: Iterable[_Unit]) -> str:
    """Unit text in reading order: lines top to bottom, each left to right."""
    ordered = sorted(units, key=lambda u: (u.y0 + u.y1) / 2)
    lines: list[list[_Unit]] = []
    for unit in ordered:
        centre = (unit.y0 + unit.y1) / 2
        if lines and lines[-1][0].y0 <= centre <= lines[-1][0].y1:
            lines[-1].append(unit)
        else:
            lines.append([unit])
    text = " ".join(u.text for line in lines for u in sorted(line, key=lambda u: u.x0) if u.text)
    return text[:READING_CHARS]


def _f1(a: Counter, b: Counter) -> float:
    total = sum(a.values()) + sum(b.values())
    if total == 0:
        return 1.0
    return 2 * sum((a & b).values()) / total


def _versus(mine: Counter, theirs: Counter) -> tuple[str, bool]:
    """One other parser's verdict on a region, and whether a number differs."""
    if not theirs:
        return "missing", False
    coverage = sum((mine & theirs).values()) / sum(mine.values())
    numbers_differ = any(_is_number(t) and t not in theirs for t in mine)
    if coverage < DISAGREE_COVERAGE or numbers_differ:
        return "disagree", numbers_differ
    if coverage >= AGREE_COVERAGE:
        return "agree", False
    return "mixed", False


def _region(index: int, region: _Unit, run: _Run, others: list[_Run], page: int) -> dict:
    own_units = run.page(page).inside(region)
    mine = Counter(t for u in own_units for t in u.tokens)
    if sum(mine.values()) < MIN_TOKENS:
        return {"box_index": index, "status": "unchecked", "numbers_differ": False}

    theirs = {other.id: other.page(page).inside(region) for other in others}
    verdicts = [_versus(mine, Counter(t for u in units for t in u.tokens)) for units in theirs.values()]
    statuses = [status for status, _ in verdicts]
    numbers_differ = any(differ for _, differ in verdicts)
    if all(status == "agree" for status in statuses):
        status = "agree"
    elif 2 * sum(status in ("disagree", "missing") for status in statuses) >= len(statuses):
        status = "disagree"
    else:
        status = "mixed"

    entry = {"box_index": index, "status": status, "numbers_differ": numbers_differ}
    if status != "agree":
        entry["readings"] = {str(run.id): _reading(own_units)}
        entry["readings"].update({str(other_id): _reading(units) for other_id, units in theirs.items()})
    return entry


def _result(run: _Run, *, not_compared: str | None = None) -> dict:
    return {
        "run_id": run.id,
        "parser_id": run.parser_id,
        "agreement": None,
        "compared_with": [],
        "truncated": run.truncated,
        "not_compared": not_compared,
        "regions": [],
    }


def compare_runs(runs: list[dict]) -> dict:
    """Agreement for each run against the other comparable runs (same document).

    A run takes part when it finished (success or partial) and has boxes. Only
    pages every taking-part run has boxes on are compared.
    """
    parsed = [_Run(run) for run in runs]
    results: dict[int, dict] = {}
    comparable: list[_Run] = []
    for run in parsed:
        if run.status not in COMPARABLE_STATUSES:
            results[run.id] = _result(run, not_compared=NOT_RUN_REASONS.get(run.status, "This run did not finish."))
        elif not run.boxes:
            results[run.id] = _result(run, not_compared="This run has no boxes.")
        else:
            comparable.append(run)

    shared = set.intersection(*(run.pages_covered for run in comparable)) if comparable else set()
    for run in comparable:
        if len(comparable) < 2:
            results[run.id] = _result(run, not_compared="No other run with boxes to compare with.")
            continue
        if not shared:
            results[run.id] = _result(run, not_compared="No pages in common with the other runs.")
            continue
        others = [other for other in comparable if other is not run]
        scores = [_f1(run.page(page).tokens, other.page(page).tokens) for other in others for page in shared]
        regions = [
            _region(index, _Unit(box), run, others, box["page"])
            for index, box in enumerate(run.boxes)
            if box.get("level") == run.region_level and box["page"] in shared
        ]
        result = _result(run)
        result.update({
            "agreement": round(sum(scores) / len(scores), 4),
            "compared_with": [other.id for other in others],
            "regions": regions,
        })
        results[run.id] = result

    return {"runs": [results[run.id] for run in parsed], "note": NOTE}
