"""Document type (digital, scanned, mixed) from the stored copy, and the cost table."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from reportlab.pdfgen import canvas

from backend.costs import COSTS, cost_for, cost_per_page, money
from backend.doctype import document_type
from tests.helpers import make_pdf, make_png


def image_and_text_pdf(path: Path, pages: list[str], picture: Path) -> Path:
    """One page per entry: "text" draws a line of text, "image" only draws a picture."""
    pdf = canvas.Canvas(str(path), pagesize=(612, 792))
    for kind in pages:
        if kind == "text":
            pdf.drawString(72, 700, "Invoice 42")
        else:
            pdf.drawImage(str(picture), 72, 72, width=400, height=600)
        pdf.showPage()
    pdf.save()
    return path


class DocumentTypeTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.picture = make_png(self.dir / "scan.png", 200, 300)

    def test_digital_pdf(self):
        path = make_pdf(self.dir / "a.pdf", [(612, 792), (612, 792)])
        self.assertEqual(document_type(path, ".pdf"), {"type": "digital", "pages": 2, "scanned_pages": 0})

    def test_scanned_pdf(self):
        path = image_and_text_pdf(self.dir / "s.pdf", ["image", "image"], self.picture)
        self.assertEqual(document_type(path, ".pdf"), {"type": "scanned", "pages": 2, "scanned_pages": 2})

    def test_mixed_pdf(self):
        path = image_and_text_pdf(self.dir / "m.pdf", ["text", "image"], self.picture)
        self.assertEqual(document_type(path, ".pdf"), {"type": "mixed", "pages": 2, "scanned_pages": 1})

    def test_image_and_office(self):
        self.assertEqual(document_type(self.picture, ".png"), {"type": "scanned", "pages": 1, "scanned_pages": 1})
        docx = self.dir / "a.docx"
        docx.write_bytes(b"not really a docx")
        self.assertEqual(document_type(docx, ".docx"), {"type": "digital", "pages": None, "scanned_pages": 0})

    def test_result_is_cached_per_file(self):
        """Loading a drawing-heavy page can take seconds, and stored copies never change."""
        import pypdfium2

        path = make_pdf(self.dir / "cached.pdf", [(612, 792)])
        with mock.patch.object(pypdfium2, "PdfDocument", wraps=pypdfium2.PdfDocument) as opened:
            first = document_type(path, ".pdf")
            second = document_type(path, ".pdf")
        self.assertEqual(first, second)
        self.assertEqual(opened.call_count, 1)

    def test_unreadable_pdf(self):
        broken = self.dir / "broken.pdf"
        broken.write_bytes(b"%PDF-1.4 nothing here")
        self.assertIsNone(document_type(broken, ".pdf"))


class CostTests(unittest.TestCase):
    def test_per_page_estimates(self):
        self.assertEqual([cost_per_page(p) for p in ("liteparse", "docling", "llamaparse", "azure")],
                         [0.0, 0.0, 0.00125, 0.01])
        self.assertIsNone(cost_per_page("unknown"))

    def test_cost_for_a_document(self):
        self.assertAlmostEqual(cost_for("azure", 9), 0.09)
        self.assertEqual(cost_for("liteparse", 9), 0.0)
        self.assertIsNone(cost_for("azure", None))

    def test_money_keeps_small_amounts_visible(self):
        self.assertEqual(money(0.09), "$0.09")
        self.assertEqual(money(12.5), "$12.50")
        self.assertEqual(money(0.00125), "$0.0013")  # not "$0.00", which reads as free

    def test_every_paid_entry_has_a_source_and_date(self):
        for parser_id, entry in COSTS.items():
            self.assertEqual(entry["checked"], "2026-12-13", parser_id)
            if entry["per_page"]:
                self.assertTrue(entry["source"], parser_id)


if __name__ == "__main__":
    unittest.main()
