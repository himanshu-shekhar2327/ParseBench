"""Estimated list price per page for each parser, in US dollars.

These are estimates for comparison, not bills: edit the numbers to match your
own plan. Local parsers cost nothing per page (your own machine does the work).
"""

from __future__ import annotations

COSTS: dict[str, dict] = {
    "liteparse": {"per_page": 0.0, "source": "Runs locally.", "checked": "2026-12-13"},
    "docling": {"per_page": 0.0, "source": "Runs locally.", "checked": "2026-12-13"},
    "llamaparse": {
        "per_page": 0.00125,
        "source": "Fast tier: 1 credit per page; $1.25 per 1,000 credits on the Pro plan "
                  "(LlamaIndex pricing page). The layout add-on may cost more.",
        "checked": "2026-12-13",
    },
    "azure": {
        "per_page": 0.01,
        "source": "Layout model: about $10 per 1,000 pages (unofficial Microsoft Q&A answer); "
                  "Azure's own price page is per region.",
        "checked": "2026-12-13",
    },
}


def cost_per_page(parser_id: str) -> float | None:
    entry = COSTS.get(parser_id)
    return None if entry is None else entry["per_page"]


def cost_for(parser_id: str, pages: int | None) -> float | None:
    """Estimated cost of one run over `pages` pages, or None when unknown."""
    per_page = cost_per_page(parser_id)
    if per_page is None or pages is None:
        return None
    return round(per_page * pages, 6)


def money(value: float) -> str:
    """Dollars with cents, or four decimals under a cent so a small cost never reads as $0.00."""
    return f"${value:.2f}" if value >= 0.01 else f"${value:.4f}"
