"""Which parser to use for documents like this one, with plain reasons.

Reads each parser's latest run of a document, the agreement between the
latest successful runs, the document type and the cost table, and turns the
numbers into a verdict. Agreement is not accuracy, so every result carries
CAVEAT, and with two parsers that disagree it refuses to pick.
"""

from __future__ import annotations

import math

from backend import history
from backend.agreement import compare_runs
from backend.boxes import levels_of
from backend.costs import cost_for, cost_per_page, money
from backend.doctype import document_type
from backend.pages import PAGEABLE_EXTENSIONS

CAVEAT = ("Agreement means the parsers read the same text, not that the text is right. "
          "Check the red areas on the page.")
PARSER_ORDER = ("liteparse", "docling", "llamaparse", "azure")
LOW_CONFIDENCE = 0.8
TWO_AGREE = 0.9
LOW_AGREEMENT = 0.6  # below this for every parser, no pick (same bar as a "different" region)
WINNER_MARGIN = 0.03
FREE_MARGIN = 0.05
_EPSILON = 1e-9


def _order(parser_id: str) -> int:
    return PARSER_ORDER.index(parser_id) if parser_id in PARSER_ORDER else len(PARSER_ORDER)


def _newest(runs: list[dict]) -> dict:
    return max(runs, key=lambda run: (run["created_at"], run["id"]))


def latest_runs(runs: list[dict]) -> list[dict]:
    """Per parser: its newest successful run, else its newest run of any status."""
    by_parser: dict[str, list[dict]] = {}
    for run in runs:
        by_parser.setdefault(run["parser_id"], []).append(run)
    latest = []
    for parser_id in sorted(by_parser, key=lambda p: (_order(p), p)):
        own = by_parser[parser_id]
        successes = [run for run in own if run["status"] == "success"]
        latest.append(_newest(successes or own))
    return latest


def low_confidence_count(boxes: list[dict]) -> int | None:
    """Boxes below LOW_CONFIDENCE at the finest level that has confidence values, or None."""
    levels = levels_of(box for box in boxes if "confidence" in box)
    if not levels:
        return None
    finest = levels[-1]
    return sum(1 for box in boxes if box.get("level") == finest and box.get("confidence", 1) < LOW_CONFIDENCE)


def _pct(value: float) -> int:
    return math.floor(value * 100 + 0.5)


def _names(rows: list[dict]) -> str:
    names = [row["parser_name"] for row in rows]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _price(per_page: float | None) -> str:
    if per_page is None:
        return "unknown"
    return "free" if per_page == 0 else f"≈${per_page:.4f}"


def _row(run: dict, compared: dict | None, pages: int | None) -> dict:
    parser_id = run["parser_id"]
    regions = compared["regions"] if compared else None
    return {
        "parser_id": parser_id,
        "parser_name": run["parser_name"],
        "run_id": run["id"],
        "status": run["status"],
        "latency_seconds": run["latency_seconds"],
        "cold_start": bool(run["cold_start"]),
        "table_count": run["table_count"],
        "agreement": compared["agreement"] if compared else None,
        "low_confidence": low_confidence_count(run.get("boxes") or []),
        "cost_per_page": cost_per_page(parser_id),
        "cost_document": cost_for(parser_id, pages),
        "disagree_regions": None if regions is None else sum(r["status"] == "disagree" for r in regions),
        "truncated": bool(compared and compared["truncated"]),
    }


def _doctype_reason(doctype: dict | None, extension: str) -> str | None:
    if not doctype:
        return None
    kind, pages, scanned = doctype["type"], doctype["pages"], doctype["scanned_pages"]
    if extension != ".pdf":
        return "This is an image, so every parser had to read it with OCR." if kind == "scanned" else None
    if kind == "scanned":
        if pages == 1:
            return "This PDF is a scanned page, so every parser had to read it with OCR."
        return f"This PDF is scanned on all {pages} pages, so every parser had to read it with OCR."
    if kind == "mixed":
        return f"{scanned} of {pages} pages are scanned, so the parsers had to read those with OCR."
    return "This PDF has a text layer on every page."


def _winner_reasons(winner: dict, best: dict, doctype_reason: str | None) -> list[str]:
    if winner is best or winner["agreement"] >= best["agreement"] - _EPSILON:
        reasons = [f"It agrees most with the other parsers: {_pct(winner['agreement'])}%."]
    else:
        reasons = [f"It agrees with the other parsers {_pct(winner['agreement'])}%, close to the best "
                   f"({best['parser_name']}, {_pct(best['agreement'])}%)."]
    if winner["table_count"] is not None:
        reasons.append(f"It found {_plural(winner['table_count'], 'table')}.")
    if winner["latency_seconds"] is not None:
        loading = " (including model loading)" if winner["cold_start"] else ""
        reasons.append(f"It took {winner['latency_seconds']:.1f} s on this document{loading}.")
    per_page = winner["cost_per_page"]
    if per_page == 0:
        reasons.append("It runs locally, so it costs nothing per page.")
    elif per_page is not None:
        here = f" (≈{money(winner['cost_document'])} for this document)" if winner["cost_document"] is not None else ""
        reasons.append(f"It costs about ${per_page:.4f} per page{here}.")
    if doctype_reason:
        reasons.append(doctype_reason)
    if winner["low_confidence"]:
        reasons.append(f"It flagged {_plural(winner['low_confidence'], 'word')} under 80% confidence: "
                       "check those first.")
    return reasons


def _two_parsers(a: dict, b: dict, doctype_reason: str | None) -> tuple[str, list[str]]:
    score = a["agreement"]
    if score < TWO_AGREE:
        places = max(a["disagree_regions"] or 0, b["disagree_regions"] or 0)
        headline = (f"{a['parser_name']} and {b['parser_name']} disagree in {_plural(places, 'place')}. "
                    "Run a third parser to see which one is right.")
        reasons = [f"They read {_pct(score)}% of the text the same way."]
    else:
        headline = (f"{a['parser_name']} and {b['parser_name']} read this document the same way "
                    f"({_pct(score)}% agreement).")
        reasons = []
        cost_a, cost_b = a["cost_per_page"], b["cost_per_page"]
        if cost_a is not None and cost_b is not None and cost_a != cost_b:
            cheap, dear = (a, b) if cost_a < cost_b else (b, a)
            reasons.append(f"{cheap['parser_name']} is cheaper: {_price(cheap['cost_per_page'])} vs "
                           f"{_price(dear['cost_per_page'])} per page.")
        time_a, time_b = a["latency_seconds"], b["latency_seconds"]
        if time_a is not None and time_b is not None and round(time_a, 1) != round(time_b, 1):
            fast, slow = (a, b) if time_a < time_b else (b, a)
            reasons.append(f"{fast['parser_name']} is faster: {fast['latency_seconds']:.1f} s vs "
                           f"{slow['latency_seconds']:.1f} s.")
        reasons.append("Run a third parser to pick a winner.")
    if doctype_reason:
        reasons.append(doctype_reason)
    return headline, reasons


def _verdict(parser_id=None, headline="", reasons=None, alternative=None) -> dict:
    return {"parser_id": parser_id, "headline": headline, "reasons": reasons or [], "alternative": alternative}


def _decide(document: dict, rows: list[dict], doctype: dict | None) -> dict:
    successes = [row for row in rows if row["status"] == "success"]
    if len(successes) < 2:
        return _verdict(headline="Run at least two parsers on this document to compare them.")

    comparable = [row for row in successes if row["agreement"] is not None]
    if len(comparable) < 2:
        if document["extension"].lower() not in PAGEABLE_EXTENSIONS:
            return _verdict(headline="ParseBench compares parsers by where text sits on the page, so it can't "
                                     "compare them on Office files. Convert the file to PDF to compare them.")
        no_boxes = [row for row in successes if row["_boxes"] == 0]
        if no_boxes:
            return _verdict(headline=f"ParseBench can't compare these runs on the page: {_names(no_boxes)} "
                                     "returned no boxes.")
        return _verdict(headline="ParseBench can't compare these runs on the page: they have no pages in common.")

    doctype_reason = _doctype_reason(doctype, document["extension"].lower())
    if len(comparable) == 2:
        headline, reasons = _two_parsers(comparable[0], comparable[1], doctype_reason)
        return _verdict(headline=headline, reasons=reasons)

    best = max(comparable, key=lambda row: (row["agreement"], -_order(row["parser_id"])))
    if best["agreement"] < LOW_AGREEMENT:
        # Picking the "least different" of parsers that all disagree would be a guess.
        return _verdict(
            headline=f"The parsers read this document very differently (best agreement {_pct(best['agreement'])}%), "
                     "so ParseBench won't pick one. Check the red areas on the page.",
            reasons=[doctype_reason] if doctype_reason else [],
        )
    close =[row for row in comparable if row["agreement"] >= best["agreement"] - WINNER_MARGIN - _EPSILON]
    winner = min(close, key=lambda row: (
        math.inf if row["cost_per_page"] is None else row["cost_per_page"],
        row["cold_start"],
        math.inf if row["latency_seconds"] is None else row["latency_seconds"],
        _order(row["parser_id"]),
    ))

    alternative = None
    if winner["cost_per_page"]:
        free = [row for row in comparable if row["cost_per_page"] == 0
                and row["agreement"] >= winner["agreement"] - FREE_MARGIN - _EPSILON]
        if free:
            pick = max(free, key=lambda row: (row["agreement"], -_order(row["parser_id"])))
            alternative = (f"{pick['parser_name']} agrees almost as well ({_pct(pick['agreement'])}%) and is free: "
                           "pick it if cost matters.")

    return _verdict(winner["parser_id"], f"Use {winner['parser_name']} for documents like this one.",
                    _winner_reasons(winner, best, doctype_reason), alternative)


def _caveats(rows: list[dict]) -> list[str]:
    caveats = [CAVEAT]
    caveats += [f"{row['parser_name']} was saved before ParseBench kept full text. Run it again for a full comparison."
                for row in rows if row["truncated"]]
    caveats += [f"{row['parser_name']}'s latest run stopped early (partial), so it is not compared."
                for row in rows if row["status"] == "partial"]
    return caveats


def recommend(document: dict, latest: list[dict], agreement: dict | None, doctype: dict | None) -> dict:
    """The recommendation for one document.

    `latest` are each parser's latest runs with their boxes (see latest_runs);
    `agreement` is compare_runs over the latest successful runs, or None.
    """
    by_run = {entry["run_id"]: entry for entry in (agreement or {}).get("runs", [])}
    rows = []
    for run in latest:
        row = _row(run, by_run.get(run["id"]), document.get("page_count"))
        row["_boxes"] = len(run.get("boxes") or [])
        rows.append(row)
    verdict = _decide(document, rows, doctype)
    for row in rows:
        del row["_boxes"]
    return {
        "document_id": document["id"],
        "filename": document["filename"],
        "doctype": doctype,
        "rows": rows,
        "verdict": verdict,
        "caveats": _caveats(rows),
    }


def report_inputs(document_id: str) -> tuple[dict, dict | None] | None:
    """The recommendation and the winner's agreement entry with its boxes (for
    the report's page image), or None when the document does not exist."""
    document = history.get_document(document_id)
    if document is None:
        return None
    latest = [history.get_run(summary["id"]) for summary in latest_runs(document["runs"])]
    latest = [run for run in latest if run is not None]
    successes = [run for run in latest if run["status"] == "success"]
    agreement = compare_runs(successes) if len(successes) >= 2 else None

    path = history.document_path(document_id)
    doctype = document_type(path, document["extension"]) if path is not None and path.is_file() else None
    rec = recommend(document, latest, agreement, doctype)

    winner = None
    parser_id = rec["verdict"]["parser_id"]
    if parser_id and agreement:
        run = next(run for run in successes if run["parser_id"] == parser_id)
        entry = next(entry for entry in agreement["runs"] if entry["run_id"] == run["id"])
        winner = {"boxes": run["boxes"], "regions": entry["regions"]}
    return rec, winner


def recommendation_for(document_id: str) -> dict | None:
    inputs = report_inputs(document_id)
    return None if inputs is None else inputs[0]
