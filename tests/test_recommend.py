"""The parser recommendation for one document, from hand-made runs and agreement."""

import unittest

from backend.recommend import CAVEAT, latest_runs, low_confidence_count, recommend

NAMES = {"liteparse": "LiteParse", "docling": "Docling", "llamaparse": "LlamaParse",
         "azure": "Azure Document Intelligence"}
DOCUMENT = {"id": "d1", "filename": "invoice.pdf", "extension": ".pdf", "page_count": 9}
WORD = {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.12, "kind": "text", "level": "word", "text": "x"}


def make_run(run_id, parser_id, status="success", latency=1.0, cold=False, tables=0, boxes=None,
             created_at="2026-12-13T10:00:00"):
    return {"id": run_id, "parser_id": parser_id, "parser_name": NAMES[parser_id], "status": status,
            "latency_seconds": latency, "cold_start": cold, "table_count": tables, "created_at": created_at,
            "boxes": [WORD] if boxes is None else boxes}


def agreement(**scores):
    """agreement(r1=(0.95, 2)) → compare_runs-shaped output: score and number of disagree regions."""
    runs = []
    for key, value in scores.items():
        score, disagree = value if isinstance(value, tuple) else (value, 0)
        runs.append({"run_id": int(key[1:]), "agreement": score, "truncated": False, "not_compared": None,
                     "regions": [{"box_index": i, "status": "disagree", "numbers_differ": False}
                                 for i in range(disagree)]})
    return {"runs": runs}


def verdict(rec):
    return rec["verdict"]


class LatestRunTests(unittest.TestCase):
    def test_newest_success_else_newest_of_any_status_in_parser_order(self):
        runs = [
            make_run(1, "azure", created_at="2026-12-10T10:00:00"),
            make_run(2, "azure", status="failed", created_at="2026-12-12T10:00:00"),
            make_run(3, "liteparse", created_at="2026-12-10T10:00:00"),
            make_run(4, "liteparse", created_at="2026-12-11T10:00:00"),
            make_run(5, "docling", status="partial", created_at="2026-12-11T10:00:00"),
            make_run(6, "docling", status="timeout", created_at="2026-12-12T10:00:00"),
        ]
        self.assertEqual([run["id"] for run in latest_runs(runs)], [4, 6, 1])

    def test_low_confidence_count(self):
        boxes = [dict(WORD, confidence=0.5), dict(WORD, confidence=0.79), dict(WORD, confidence=0.8),
                 dict(WORD, level="line", confidence=0.1)]
        self.assertEqual(low_confidence_count(boxes), 2)
        self.assertIsNone(low_confidence_count([WORD]))


class VerdictTests(unittest.TestCase):
    def test_fewer_than_two_successes(self):
        rec = recommend(DOCUMENT, [make_run(1, "liteparse"), make_run(2, "azure", status="failed")], None, None)
        self.assertEqual(verdict(rec), {"parser_id": None, "reasons": [], "alternative": None,
                                        "headline": "Run at least two parsers on this document to compare them."})

    def test_two_that_agree_names_cheaper_and_faster(self):
        runs = [make_run(1, "liteparse", latency=1.2), make_run(2, "azure", latency=4.5)]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.95, r2=0.95), None)
        self.assertEqual(verdict(rec)["parser_id"], None)
        self.assertEqual(verdict(rec)["headline"],
                         "LiteParse and Azure Document Intelligence read this document the same way (95% agreement).")
        self.assertEqual(verdict(rec)["reasons"], [
            "LiteParse is cheaper: free vs ≈$0.0100 per page.",
            "LiteParse is faster: 1.2 s vs 4.5 s.",
            "Run a third parser to pick a winner.",
        ])

    def test_two_that_disagree(self):
        runs = [make_run(1, "liteparse"), make_run(2, "azure")]
        rec = recommend(DOCUMENT, runs, agreement(r1=(0.7, 3), r2=(0.7, 5)), None)
        self.assertEqual(verdict(rec)["headline"],
                         "LiteParse and Azure Document Intelligence disagree in 5 places. "
                         "Run a third parser to see which one is right.")
        self.assertEqual(verdict(rec)["reasons"], ["They read 70% of the text the same way."])

    def test_three_best_agreement_wins(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "azure")]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.80, r2=0.82, r3=0.96), None)
        self.assertEqual(verdict(rec)["parser_id"], "azure")
        self.assertEqual(verdict(rec)["headline"], "Use Azure Document Intelligence for documents like this one.")
        self.assertEqual(verdict(rec)["reasons"][0], "It agrees most with the other parsers: 96%.")

    def test_within_margin_cheapest_then_fastest_warm(self):
        runs = [make_run(1, "liteparse", latency=0.5, cold=True), make_run(2, "docling", latency=3.0),
                make_run(3, "azure", latency=2.0)]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.94, r2=0.95, r3=0.96), None)
        self.assertEqual(verdict(rec)["parser_id"], "docling")
        self.assertEqual(verdict(rec)["reasons"][0],
                         "It agrees with the other parsers 95%, close to the best (Azure Document Intelligence, 96%).")

    def test_free_alternative(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "azure")]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.92, r2=0.85, r3=0.97), None)
        self.assertEqual(verdict(rec)["parser_id"], "azure")
        self.assertEqual(verdict(rec)["alternative"],
                         "LiteParse agrees almost as well (92%) and is free: pick it if cost matters.")

    def test_no_pick_when_every_parser_mostly_disagrees(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "llamaparse")]
        doctype = {"type": "scanned", "pages": 4, "scanned_pages": 4}
        rec = recommend(DOCUMENT, runs, agreement(r1=0.17, r2=0.15, r3=0.21), doctype)
        self.assertEqual(verdict(rec), {
            "parser_id": None,
            "headline": "The parsers read this document very differently (best agreement 21%), "
                        "so ParseBench won't pick one. Check the red areas on the page.",
            "reasons": ["This PDF is scanned on all 4 pages, so every parser had to read it with OCR."],
            "alternative": None,
        })

    def test_no_alternative_when_free_parser_is_far_behind(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "azure")]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.80, r2=0.85, r3=0.97), None)
        self.assertIsNone(verdict(rec)["alternative"])

    def test_reasons_include_tables_time_cost_doctype_low_confidence(self):
        low = [dict(WORD, confidence=0.5)] * 37
        runs = [make_run(1, "liteparse"), make_run(2, "docling"),
                make_run(3, "azure", latency=4.5, cold=True, tables=2, boxes=low)]
        doctype = {"type": "scanned", "pages": 9, "scanned_pages": 9}
        rec = recommend(DOCUMENT, runs, agreement(r1=0.8, r2=0.8, r3=0.96), doctype)
        self.assertEqual(verdict(rec)["reasons"], [
            "It agrees most with the other parsers: 96%.",
            "It found 2 tables.",
            "It took 4.5 s on this document (including model loading).",
            "It costs about $0.0100 per page (≈$0.09 for this document).",
            "This PDF is scanned on all 9 pages, so every parser had to read it with OCR.",
            "It flagged 37 words under 80% confidence: check those first.",
        ])
        self.assertEqual(rec["doctype"], doctype)

    def test_free_winner_and_mixed_document(self):
        runs = [make_run(1, "liteparse", tables=1), make_run(2, "docling"), make_run(3, "azure")]
        doctype = {"type": "mixed", "pages": 9, "scanned_pages": 3}
        rec = recommend(DOCUMENT, runs, agreement(r1=0.97, r2=0.8, r3=0.8), doctype)
        self.assertIn("It runs locally, so it costs nothing per page.", verdict(rec)["reasons"])
        self.assertIn("It found 1 table.", verdict(rec)["reasons"])
        self.assertIn("3 of 9 pages are scanned, so the parsers had to read those with OCR.", verdict(rec)["reasons"])

    def test_small_document_cost_is_not_shown_as_zero(self):
        one_page = dict(DOCUMENT, page_count=1)
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "llamaparse")]
        rec = recommend(one_page, runs, agreement(r1=0.8, r2=0.8, r3=0.96), None)
        self.assertIn("It costs about $0.0013 per page (≈$0.0013 for this document).", verdict(rec)["reasons"])

    def test_no_boxes_means_no_pick(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling", boxes=[]), make_run(3, "llamaparse", boxes=[])]
        compared = agreement(r1=None, r2=None, r3=None)
        rec = recommend(DOCUMENT, runs, compared, None)
        self.assertEqual(verdict(rec)["parser_id"], None)
        self.assertEqual(verdict(rec)["headline"],
                         "ParseBench can't compare these runs on the page: Docling and LlamaParse returned no boxes.")

    def test_office_file_cannot_be_compared(self):
        docx = dict(DOCUMENT, filename="a.docx", extension=".docx", page_count=None)
        runs = [make_run(1, "liteparse", boxes=[]), make_run(2, "docling", boxes=[])]
        rec = recommend(docx, runs, agreement(r1=None, r2=None), {"type": "digital", "pages": None, "scanned_pages": 0})
        self.assertEqual(verdict(rec)["headline"],
                         "ParseBench compares parsers by where text sits on the page, so it can't compare them "
                         "on Office files. Convert the file to PDF to compare them.")
        self.assertIsNone(rec["rows"][0]["cost_document"])

    def test_rows(self):
        runs = [make_run(1, "liteparse", latency=1.2), make_run(2, "azure", status="partial")]
        rec = recommend(DOCUMENT, runs, agreement(r1=0.95), None)
        self.assertEqual(rec["rows"][0], {
            "parser_id": "liteparse", "parser_name": "LiteParse", "run_id": 1, "status": "success",
            "latency_seconds": 1.2, "cold_start": False, "table_count": 0, "agreement": 0.95,
            "low_confidence": None, "cost_per_page": 0.0, "cost_document": 0.0, "disagree_regions": 0,
            "truncated": False,
        })
        self.assertEqual((rec["rows"][1]["status"], rec["rows"][1]["agreement"]), ("partial", None))
        self.assertEqual(rec["rows"][1]["cost_document"], 0.09)

    def test_caveats(self):
        runs = [make_run(1, "liteparse"), make_run(2, "docling"), make_run(3, "azure", status="partial")]
        compared = agreement(r1=0.9, r2=0.9)
        compared["runs"][1]["truncated"] = True
        rec = recommend(DOCUMENT, runs, compared, None)
        self.assertEqual(rec["caveats"], [
            CAVEAT,
            "Docling was saved before ParseBench kept full text. Run it again for a full comparison.",
            "Azure Document Intelligence's latest run stopped early (partial), so it is not compared.",
        ])
        self.assertEqual(CAVEAT, "Agreement means the parsers read the same text, not that the text is right. "
                                 "Check the red areas on the page.")


if __name__ == "__main__":
    unittest.main()
