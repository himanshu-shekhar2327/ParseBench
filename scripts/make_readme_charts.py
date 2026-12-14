"""Draw the README charts from the saved benchmark results.

Reads results/*.csv (and the invoice-check numbers in
backend/benchmark_metrics.py) and writes a light and a dark SVG of each chart
to docs/images/. Uses only the standard library, so it needs no plotting
package.

Usage, from the repository root:
    python scripts/compute_text_agreement.py   # only if outputs/ changed
    python scripts/make_readme_charts.py
"""

from html import escape
from pathlib import Path
from statistics import median
import csv
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.benchmark_metrics import ACCURACY_RESULTS  # noqa: E402

RESULTS = ROOT / "results"
TARGET = ROOT / "docs" / "images"

PARSERS = ["liteparse", "docling", "llamaparse", "azure"]
NAMES = {"liteparse": "LiteParse", "docling": "Docling",
         "llamaparse": "LlamaParse", "azure": "Azure DI"}

THEMES = {
    "light": {"surface": "#ffffff", "ink": "#191919", "ink2": "#666666",
              "grid": "#e7e7e7", "axis": "#c2c2c2", "mark": "#257de0",
              "muted": "#8f8f8f", "border": "#d0d7de"},
    "dark": {"surface": "#191919", "ink": "#efefef", "ink2": "#9c9c9c",
             "grid": "#303030", "axis": "#474747", "mark": "#338ced",
             "muted": "#6e6e6e", "border": "#30363d"},
}

FONT = "system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
WIDTH = 760
LEFT = 24          # card padding
LABELS = 150       # row-label column


# ---------------------------------------------------------------- data

def read_csv(name: str) -> list[dict]:
    with (RESULTS / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def research_latencies() -> dict[str, list[float]]:
    """Seconds per successful research-paper run, per parser."""
    research = {r["document_id"] for r in read_csv("benchmark_manifest.csv")
                if r["category"] == "research_pdf"}
    out = {}
    for parser in PARSERS:
        rows = read_csv(f"{parser}_full_benchmark.csv")
        out[parser] = [float(r["duration_seconds"]) for r in rows
                       if r["document_id"] in research and r["status"] == "success"]
    return out


def pair_agreement() -> list[dict]:
    """Median text and number F1 per parser pair, on the research papers."""
    rows = [r for r in read_csv("parser_text_agreement.csv")
            if r["category"] == "research_pdf"]
    pairs = []
    for i, a in enumerate(PARSERS):
        for b in PARSERS[i + 1:]:
            mine = [r for r in rows if r["parser_a"] == a and r["parser_b"] == b]
            if not mine:
                continue
            pairs.append({
                "a": a, "b": b, "n": len(mine),
                "text": median(float(r["text_f1"]) for r in mine),
                "numbers": median(float(r["number_f1"]) for r in mine if r["number_f1"]),
                "azure": "azure" in (a, b),
            })
    pairs.sort(key=lambda p: (p["azure"], -p["text"]))
    return pairs


# ---------------------------------------------------------------- SVG bits

def text(x, y, s, *, size=12, fill, anchor="start", weight=400, extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}" {extra}>{escape(s)}</text>')


def bar(x0, x1, y, h, fill, r=4):
    """Horizontal bar, square at the baseline, 4px rounded data end."""
    w = x1 - x0
    if w <= 0:
        return ""
    if w <= r:
        return f'<rect x="{x0:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" fill="{fill}"/>'
    return (f'<path d="M{x0:.1f},{y:.1f} H{x1 - r:.1f} A{r},{r} 0 0 1 {x1:.1f},{y + r:.1f} '
            f'V{y + h - r:.1f} A{r},{r} 0 0 1 {x1 - r:.1f},{y + h:.1f} H{x0:.1f} Z" fill="{fill}"/>')


def card(height, t, title, subtitle, body, note):
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" font-family="{FONT}" role="img" '
        f'aria-label="{escape(title)}">',
        f'<title>{escape(title)}</title>',
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="8" '
        f'fill="{t["surface"]}" stroke="{t["border"]}"/>',
        text(LEFT, 34, title, size=16, fill=t["ink"], weight=600),
        text(LEFT, 54, subtitle, size=12, fill=t["ink2"]),
        *body,
    ]
    for i, line in enumerate(note):
        lines.append(text(LEFT, height - 16 - 16 * (len(note) - 1 - i), line, size=11, fill=t["ink2"]))
    lines.append("</svg>")
    return "\n".join(lines)


def x_axis(x0, x1, y_top, y_bottom, ticks, scale, fmt, t):
    out = []
    for value in ticks:
        x = scale(value)
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y_top}" y2="{y_bottom}" '
                   f'stroke="{t["grid"] if value else t["axis"]}" stroke-width="1"/>')
        out.append(text(x, y_bottom + 16, fmt(value), size=11, fill=t["ink2"], anchor="middle",
                        extra='style="font-variant-numeric: tabular-nums"'))
    return out


# ---------------------------------------------------------------- charts

def latency_chart(t) -> str:
    data = research_latencies()
    top, row_h = 76, 52
    plot_x0, plot_x1 = LEFT + LABELS, WIDTH - 40
    vmax = 100
    scale = lambda v: plot_x0 + (plot_x1 - plot_x0) * v / vmax  # noqa: E731
    bottom = top + row_h * len(PARSERS)
    body = x_axis(plot_x0, plot_x1, top, bottom, range(0, 101, 20), scale,
                  lambda v: f"{v} s", t)
    for i, parser in enumerate(PARSERS):
        cy = top + row_h * i + row_h / 2
        values = data[parser]
        muted = parser == "azure"
        colour = t["muted"] if muted else t["mark"]
        label = NAMES[parser] + ("*" if muted else "")
        body.append(text(LEFT, cy - 2, label, size=13, fill=t["ink"], weight=600))
        body.append(text(LEFT, cy + 14, f"{len(values)} papers", size=11, fill=t["ink2"]))
        for j, value in enumerate(sorted(values)):
            jitter = ((j * 7) % 5 - 2) * 3.2
            body.append(f'<circle cx="{scale(min(value, vmax)):.1f}" cy="{cy + jitter:.1f}" r="4.5" '
                        f'fill="{colour}" fill-opacity="0.85" stroke="{t["surface"]}" stroke-width="2"/>')
        m = median(values)
        mx = scale(m)
        body.append(f'<line x1="{mx:.1f}" x2="{mx:.1f}" y1="{cy - 17}" y2="{cy + 17}" '
                    f'stroke="{t["ink"]}" stroke-width="2" stroke-linecap="round"/>')
        body.append(text(mx + 6, cy - 12, f"median {m:.1f} s", size=11, fill=t["ink"], weight=600))
    note = [
        "Each dot is one paper (9–42 pages), parsed once. The slowest LiteParse and Docling dots are the first paper of the batch,",
        "which includes loading the models.  * Azure returned only about the first 2 pages of each paper, so its times are not comparable.",
    ]
    return card(bottom + 70, t, "How long each parser took per document",
                "25 research papers from arXiv · seconds per document (lower is faster)", body, note)


def agreement_chart(t) -> str:
    pairs = pair_agreement()
    top, row_h, bar_h = 96, 34, 14
    label_w = 190
    gap = 36
    panel_w = (WIDTH - LEFT * 2 - label_w - gap) / 2
    panels = [("text", "All words and numbers"), ("numbers", "Numbers only")]
    bottom = top + row_h * len(pairs)
    body = []
    for k, (key, heading) in enumerate(panels):
        x0 = LEFT + label_w + k * (panel_w + gap)
        x1 = x0 + panel_w - 44
        scale = lambda v, x0=x0, x1=x1: x0 + (x1 - x0) * v  # noqa: E731
        body.append(text(x0, top - 14, heading, size=12, fill=t["ink"], weight=600))
        body += x_axis(x0, x1, top, bottom, [0, 0.5, 1.0], scale, lambda v: f"{v * 100:.0f}%", t)
        for i, p in enumerate(pairs):
            y = top + row_h * i + (row_h - bar_h) / 2
            colour = t["muted"] if p["azure"] else t["mark"]
            body.append(bar(x0, scale(p[key]), y, bar_h, colour))
            body.append(text(scale(p[key]) + 6, y + bar_h - 3, f"{p[key] * 100:.0f}%",
                             size=11, fill=t["ink"], weight=600))
    for i, p in enumerate(pairs):
        cy = top + row_h * i + row_h / 2 + 4
        label = f"{NAMES[p['a']]} ↔ {NAMES[p['b']]}" + ("*" if p["azure"] else "")
        body.append(text(LEFT, cy, label, size=12, fill=t["ink"]))
    note = [
        "Median over 25 papers of the overlap (F1) between two parsers' extracted words, after removing Markdown and number formatting.",
        "Agreement is not accuracy: parsers can agree on the same mistake.  * Azure returned only about the first 2 pages of each paper.",
    ]
    return card(bottom + 76, t, "How much of the same text two parsers extracted",
                "Pairs of parsers on the same 25 research papers (higher means they read the same thing)", body, note)


def accuracy_chart(t) -> str:
    top, row_h, bar_h = 96, 38, 16
    label_w = 120
    gap = 40
    panel_w = (WIDTH - LEFT * 2 - label_w - gap) / 2
    panels = [("field", "Invoice fields found"), ("structure", "Table rows kept intact")]
    bottom = top + row_h * len(PARSERS)
    body = []
    for k, (key, heading) in enumerate(panels):
        x0 = LEFT + label_w + k * (panel_w + gap)
        x1 = x0 + panel_w - 48
        scale = lambda v, x0=x0, x1=x1: x0 + (x1 - x0) * v / 100  # noqa: E731
        body.append(text(x0, top - 14, heading, size=12, fill=t["ink"], weight=600))
        body += x_axis(x0, x1, top, bottom, [0, 50, 100], scale, lambda v: f"{v}%", t)
        for i, parser in enumerate(PARSERS):
            result = ACCURACY_RESULTS[parser]
            value = result[f"{key}_accuracy_percent"]
            y = top + row_h * i + (row_h - bar_h) / 2
            body.append(bar(x0, scale(value), y, bar_h, t["mark"]))
            body.append(text(scale(value) + 6, y + bar_h - 3, f"{value:.0f}%",
                             size=11, fill=t["ink"], weight=600))
    for i, parser in enumerate(PARSERS):
        cy = top + row_h * i + row_h / 2 + 4
        body.append(text(LEFT, cy, NAMES[parser], size=13, fill=t["ink"], weight=600))
    note = [
        "7 fields and 2 table rows of one synthetic invoice, checked in 5 versions of it (DOCX, XLSX, PPTX, PNG, scanned PDF);",
        "Azure in 4 (PDF, 2 PNGs, scanned PDF), as it reads no Office files. A small, targeted test, not overall accuracy.",
    ]
    return card(bottom + 72, t, "Invoice checks against a known answer",
                "Share of checks passed on the synthetic invoice (higher is better)", body, note)


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    charts = {"chart-latency": latency_chart, "chart-agreement": agreement_chart,
              "chart-invoice-accuracy": accuracy_chart}
    for name, draw in charts.items():
        for mode, theme in THEMES.items():
            path = TARGET / f"{name}-{mode}.svg"
            path.write_text(draw(theme) + "\n", encoding="utf-8")
            print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
