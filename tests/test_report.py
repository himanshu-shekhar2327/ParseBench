"""The one-page PDF report: its text, and the endpoint that builds it."""

import unittest

import pypdfium2
from PIL import Image

from backend.recommend import CAVEAT
from backend.report import build_report
from tests.test_library_api import LibraryApiTestCase, text_boxes


def row(parser_id, name, agreement, per_page, document, status="success"):
    return {"parser_id": parser_id, "parser_name": name, "run_id": 1, "status": status,
            "latency_seconds": 2.5, "cold_start": False, "table_count": 1, "agreement": agreement,
            "low_confidence": None, "cost_per_page": per_page, "cost_document": document,
            "disagree_regions": 0, "truncated": False}


RECOMMENDATION = {
    "document_id": "d1",
    "filename": "invoice.pdf",
    "doctype": {"type": "scanned", "pages": 9, "scanned_pages": 9},
    "rows": [row("liteparse", "LiteParse", 0.92, 0.0, 0.0),
             row("azure", "Azure Document Intelligence", 0.96, 0.01, 0.09),
             row("docling", "Docling", None, 0.0, 0.0, status="failed")],
    "verdict": {
        "parser_id": "azure",
        "headline": "Use Azure Document Intelligence for documents like this one.",
        "reasons": ["It agrees most with the other parsers: 96%.",
                    "It costs about $0.0100 per page (≈$0.09 for this document)."],
        "alternative": "LiteParse agrees almost as well (92%) and is free: pick it if cost matters.",
    },
    "caveats": [CAVEAT],
}


def pdf_text(data: bytes) -> str:
    pdf = pypdfium2.PdfDocument(data)
    try:
        text = " ".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    finally:
        pdf.close()
    return " ".join(text.split())


class BuildReportTests(unittest.TestCase):
    def test_report_text(self):
        data = build_report(RECOMMENDATION, Image.new("RGB", (400, 520), "white"), "2026-12-13")
        self.assertTrue(data.startswith(b"%PDF"))
        text = pdf_text(data)
        for expected in ["invoice.pdf", "Scanned", RECOMMENDATION["verdict"]["headline"],
                         *RECOMMENDATION["verdict"]["reasons"], RECOMMENDATION["verdict"]["alternative"],
                         CAVEAT, "Agreement", "96%", "92%", "≈$0.0100", "Free", "Failed",
                         "Generated 2026-12-13 by ParseBench"]:
            self.assertIn(expected, text)

    def test_small_document_cost_is_not_shown_as_zero(self):
        rec = dict(RECOMMENDATION, rows=[row("llamaparse", "LlamaParse", 0.96, 0.00125, 0.00125)])
        text = pdf_text(build_report(rec, None, "2026-12-13"))
        self.assertIn("≈$0.0013 ≈$0.0013", text)

    def test_report_without_image_or_verdict(self):
        rec = dict(RECOMMENDATION, verdict={"parser_id": None, "reasons": [], "alternative": None,
                                            "headline": "Run at least two parsers on this document to compare them."},
                   doctype=None)
        text = pdf_text(build_report(rec, None, "2026-12-13"))
        self.assertIn("Run at least two parsers on this document to compare them.", text)


class ReportEndpointTests(LibraryApiTestCase):
    def test_report_pdf(self):
        document_id = self.store()
        for parser in ("liteparse", "docling", "azure"):
            self.run_on(document_id, parser, boxes=text_boxes("Invoice number 42"))
        r = self.client.get(f"/api/documents/{document_id}/report.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertEqual(r.headers["content-disposition"], 'attachment; filename="a-parsebench-report.pdf"')
        # run_on stores parser.title() as the name, hence "Liteparse".
        self.assertIn("Use Liteparse for documents like this one.", pdf_text(r.content))

    def test_unknown_document_is_404(self):
        r = self.client.get("/api/documents/nope/report.pdf")
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "Document not found."))


if __name__ == "__main__":
    unittest.main()
