"""How much of the same text did each pair of parsers extract?

Reads the batch-benchmark Markdown outputs in outputs/<parser>_full/ and
writes results/parser_text_agreement.csv: one row per document and pair of
parsers, with the token F1 of their whole outputs and the F1 of the numbers
alone.

Tokens come from backend.agreement.tokens, the same tokenizer the app uses
for its agreement view: lowercase words and numbers, with Markdown symbols
ignored and number formatting removed ("4,520.00" and "4520" match).

This is agreement, not accuracy: two parsers can agree on the same mistake.

Usage, from the repository root:
    python scripts/compute_text_agreement.py
"""

from collections import Counter
from itertools import combinations
from pathlib import Path
import csv
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.agreement import tokens  # noqa: E402

PARSERS = ["liteparse", "docling", "llamaparse", "azure"]
OUTPUTS = ROOT / "outputs"
MANIFEST = ROOT / "results" / "benchmark_manifest.csv"
TARGET = ROOT / "results" / "parser_text_agreement.csv"


def f1(a: Counter, b: Counter) -> float | None:
    total = sum(a.values()) + sum(b.values())
    if not total:
        return None
    return 2 * sum((a & b).values()) / total


def is_number(token: str) -> bool:
    return token[0].isdigit()


def read_tokens(parser: str, relative_path: str) -> Counter | None:
    path = OUTPUTS / f"{parser}_full" / Path(relative_path).with_suffix(".md")
    if not path.is_file():
        return None
    return Counter(tokens(path.read_text(encoding="utf-8", errors="replace")))


def main() -> None:
    with MANIFEST.open(newline="", encoding="utf-8") as handle:
        documents = list(csv.DictReader(handle))

    rows = []
    for document in documents:
        found = {p: read_tokens(p, document["relative_path"]) for p in PARSERS}
        for a, b in combinations(PARSERS, 2):
            if found[a] is None or found[b] is None:
                continue
            numbers_a = Counter({t: n for t, n in found[a].items() if is_number(t)})
            numbers_b = Counter({t: n for t, n in found[b].items() if is_number(t)})
            text_f1 = f1(found[a], found[b])
            number_f1 = f1(numbers_a, numbers_b)
            rows.append({
                "document_id": document["document_id"],
                "category": document["category"],
                "parser_a": a,
                "parser_b": b,
                "tokens_a": sum(found[a].values()),
                "tokens_b": sum(found[b].values()),
                "text_f1": "" if text_f1 is None else round(text_f1, 4),
                "number_f1": "" if number_f1 is None else round(number_f1, 4),
            })

    with TARGET.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {TARGET.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
