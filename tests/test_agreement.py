"""Agreement between saved runs of one document, from synthetic boxes."""

import time
import unittest

from backend.agreement import NOTE, compare_runs, tokens


def box(page, x0, y0, x1, y1, text, level="word", kind="text"):
    return {"page": page, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "kind": kind, "level": level, "text": text}


def line(page, y, text, words=True):
    """A block across the page at height y, plus one word box per word laid out left to right."""
    boxes = [box(page, 0.05, y, 0.95, y + 0.03, text, level="block")]
    if words:
        for i, word in enumerate(text.split()):
            x0 = 0.1 + i * 0.08
            boxes.append(box(page, x0, y + 0.005, x0 + 0.07, y + 0.025, word))
    return boxes


def run(run_id, lines, parser_id="liteparse", status="success", words=True):
    boxes = [b for page, y, text in lines for b in line(page, y, text, words)]
    return {"id": run_id, "parser_id": parser_id, "status": status, "boxes": boxes}


def result(out, run_id):
    return next(r for r in out["runs"] if r["run_id"] == run_id)


def regions(out, run_id):
    return result(out, run_id)["regions"]


class TokenTests(unittest.TestCase):
    def test_lowercase_nfkc_and_punctuation(self):
        self.assertEqual(tokens("Ｉnvoice No: A-12"), ["invoice", "no", "a", "12"])

    def test_numbers_drop_separators_currency_and_trailing_zeros(self):
        self.assertEqual(tokens("Total $4,520.00"), ["total", "4520"])
        self.assertEqual(tokens("4520 1.50 0.0 10.0"), ["4520", "1.5", "0", "10"])


class CompareTests(unittest.TestCase):
    def test_identical_runs_agree_everywhere(self):
        lines = [(1, 0.1, "Invoice number 42"), (1, 0.2, "Total 4,520.00")]
        out = compare_runs([run(1, lines), run(2, lines, "azure"), run(3, lines, "docling")])
        self.assertEqual(out["note"], NOTE)
        first = result(out, 1)
        self.assertEqual((first["agreement"], first["compared_with"], first["not_compared"], first["truncated"]),
                         (1.0, [2, 3], None, False))
        self.assertEqual([r["status"] for r in first["regions"]], ["agree", "agree"])
        self.assertEqual([r["box_index"] for r in first["regions"]], [0, 4])
        self.assertNotIn("readings", first["regions"][0])

    def test_number_difference_is_red_with_readings(self):
        out = compare_runs([
            run(1, [(1, 0.1, "Total 4,520.00")]),
            run(2, [(1, 0.1, "Total 4,620.00")], "azure"),
            run(3, [(1, 0.1, "Total 4,520.00")], "docling"),
        ])
        region = regions(out, 1)[0]
        self.assertEqual((region["status"], region["numbers_differ"]), ("disagree", True))
        self.assertEqual(region["readings"], {"1": "Total 4,520.00", "2": "Total 4,620.00", "3": "Total 4,520.00"})

    def test_same_number_written_differently_agrees(self):
        out = compare_runs([run(1, [(1, 0.1, "Total $4,520.00")]), run(2, [(1, 0.1, "Total 4520")], "azure")])
        self.assertEqual(regions(out, 1)[0]["status"], "agree")

    def test_missing_text_is_red_and_lowers_both_scores(self):
        out = compare_runs([
            run(1, [(1, 0.1, "Invoice number 42"), (1, 0.5, "Thank you for your order")]),
            run(2, [(1, 0.1, "Invoice number 42")], "azure"),
        ])
        statuses = [r["status"] for r in regions(out, 1)]
        self.assertEqual(statuses, ["agree", "disagree"])
        self.assertEqual(regions(out, 1)[1]["readings"]["2"], "")
        self.assertEqual(round(result(out, 1)["agreement"], 3), 0.545)  # F1 of 3 shared tokens, 8 vs 3
        self.assertEqual(result(out, 1)["agreement"], result(out, 2)["agreement"])

    def test_partial_coverage_is_mixed(self):
        out = compare_runs([
            run(1, [(1, 0.1, "alpha beta gamma delta epsilon zeta eta theta iota kappa")]),
            run(2, [(1, 0.1, "alpha beta gamma delta epsilon zeta eta theta")], "azure"),
        ])
        region = regions(out, 1)[0]
        self.assertEqual((region["status"], region["numbers_differ"]), ("mixed", False))
        self.assertIn("readings", region)

    def test_single_token_region_is_unchecked(self):
        out = compare_runs([run(1, [(1, 0.1, "Total")]), run(2, [(1, 0.1, "Total")], "azure")])
        region = regions(out, 1)[0]
        self.assertEqual(region["status"], "unchecked")
        self.assertNotIn("readings", region)

    def test_block_only_parser_units_are_its_blocks(self):
        words = run(1, [(1, 0.1, "Invoice 42"), (1, 0.15, "Total 4,520.00")])
        blocks = {"id": 2, "parser_id": "docling", "status": "success",
                  "boxes": [box(1, 0.05, 0.1, 0.95, 0.2, "Invoice 42 Total 4,520.00", level="block")]}
        out = compare_runs([words, blocks])
        self.assertEqual([r["status"] for r in regions(out, 1)], ["agree", "agree"])
        self.assertEqual([r["status"] for r in regions(out, 2)], ["agree"])

    def test_only_shared_pages_compared(self):
        out = compare_runs([
            run(1, [(1, 0.1, "Page one text"), (2, 0.1, "Page two text")]),
            run(2, [(1, 0.1, "Page one text")], "docling", status="partial"),
        ])
        boxes = run(1, [(1, 0.1, "Page one text"), (2, 0.1, "Page two text")])["boxes"]
        self.assertEqual({boxes[r["box_index"]]["page"] for r in regions(out, 1)}, {1})
        self.assertEqual(result(out, 1)["agreement"], 1.0)

    def test_run_without_boxes_not_compared(self):
        lines = [(1, 0.1, "Invoice number 42")]
        empty = {"id": 3, "parser_id": "llamaparse", "status": "success", "boxes": []}
        out = compare_runs([run(1, lines), run(2, lines, "azure"), empty])
        self.assertEqual(result(out, 3), {
            "run_id": 3, "parser_id": "llamaparse", "agreement": None, "compared_with": [],
            "truncated": False, "not_compared": "This run has no boxes.", "regions": []})
        self.assertEqual(result(out, 1)["compared_with"], [2])

    def test_failed_and_timed_out_runs_not_compared(self):
        lines = [(1, 0.1, "Invoice number 42")]
        out = compare_runs([run(1, lines), run(2, lines, "azure"),
                            run(3, lines, "docling", status="failed"), run(4, lines, "llamaparse", status="timeout")])
        self.assertEqual(result(out, 3)["not_compared"], "This run failed.")
        self.assertEqual(result(out, 4)["not_compared"], "This run timed out.")
        self.assertEqual(result(out, 1)["compared_with"], [2])

    def test_fewer_than_two_comparable_runs(self):
        empty = {"id": 2, "parser_id": "llamaparse", "status": "success", "boxes": []}
        out = compare_runs([run(1, [(1, 0.1, "Invoice number 42")]), empty])
        self.assertEqual((result(out, 1)["agreement"], result(out, 1)["regions"]), (None, []))
        self.assertEqual(result(out, 1)["not_compared"], "No other run with boxes to compare with.")

    def test_run_with_lines_only_uses_lines_as_regions(self):
        lines_only = {"id": 2, "parser_id": "liteparse", "status": "success",
                      "boxes": [box(1, 0.05, 0.1, 0.95, 0.13, "Invoice number 42", level="line")]}
        out = compare_runs([run(1, [(1, 0.1, "Invoice number 42")], "azure"), lines_only])
        self.assertEqual([(r["box_index"], r["status"]) for r in regions(out, 2)], [(0, "agree")])

    def test_truncated_flag_for_old_block_text(self):
        old_blocks = {"id": 1, "parser_id": "docling", "status": "success",
                      "boxes": [box(1, 0.05, 0.1, 0.95, 0.2, "x" * 300, level="block")]}
        words = run(2, [(1, 0.1, "x" * 300)])
        out = compare_runs([old_blocks, words])
        self.assertEqual((result(out, 1)["truncated"], result(out, 2)["truncated"]), (True, False))

    def test_reading_order_left_to_right_on_a_line(self):
        reversed_words = {"id": 1, "parser_id": "azure", "status": "success", "boxes": [
            box(1, 0.05, 0.1, 0.95, 0.13, "Total 4,520.00", level="block"),
            # Same line, but the right-hand word sits a little higher.
            box(1, 0.2, 0.100, 0.3, 0.121, "4,520.00"),
            box(1, 0.1, 0.102, 0.18, 0.125, "Total"),
        ]}
        out = compare_runs([reversed_words, run(2, [(1, 0.1, "Total 9")])])
        self.assertEqual(regions(out, 1)[0]["readings"]["1"], "Total 4,520.00")

    def test_large_document_is_fast(self):
        text = "alpha beta gamma delta 1,234.50 epsilon zeta eta theta iota"
        lines = [(page, 0.02 + i * 0.024, text) for page in range(1, 31) for i in range(40)]
        runs = [run(i, lines, parser) for i, parser in enumerate(["liteparse", "docling", "llamaparse", "azure"], 1)]
        started = time.perf_counter()
        out = compare_runs(runs)
        self.assertLess(time.perf_counter() - started, 10)
        self.assertEqual(result(out, 1)["agreement"], 1.0)


if __name__ == "__main__":
    unittest.main()
