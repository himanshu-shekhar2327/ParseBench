"""backend.pages renders PDF pages and images to JPEG data URLs."""

import tempfile
import unittest
from pathlib import Path

from backend.pages import UnsupportedPagesFormat, render_pages
from tests.helpers import make_pdf, make_png

LETTER = (612, 792)
A4_LANDSCAPE = (842, 595)


class RenderPagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_pdf_two_pages_rendered(self):
        pdf = make_pdf(self.dir / "two.pdf", [LETTER, A4_LANDSCAPE])
        out = render_pages(pdf)
        self.assertEqual((out["page_count"], out["rendered_pages"], out["note"]), (2, 2, None))
        p1, p2 = out["pages"]
        self.assertEqual((p1["page"], p2["page"]), (1, 2))
        self.assertLessEqual(abs(max(p1["width_px"], p1["height_px"]) - 1600), 1)
        self.assertGreater(p1["height_px"], p1["width_px"])
        self.assertGreater(p2["width_px"], p2["height_px"])  # landscape kept
        self.assertTrue(p1["image"].startswith("data:image/jpeg;base64,"))

    def test_cap_and_note(self):
        pdf = make_pdf(self.dir / "three.pdf", [LETTER, LETTER, LETTER])
        out = render_pages(pdf, max_pages=2)
        self.assertEqual((out["page_count"], out["rendered_pages"], len(out["pages"])), (3, 2, 2))
        self.assertEqual(out["note"], "Showing the first 2 of 3 pages.")

    def test_png_single_page_not_upscaled(self):
        png = make_png(self.dir / "small.png", 400, 300)
        out = render_pages(png)
        page = out["pages"][0]
        self.assertEqual((out["page_count"], page["width_px"], page["height_px"]), (1, 400, 300))
        self.assertTrue(page["image"].startswith("data:image/jpeg;base64,"))

    def test_large_image_downscaled_to_long_side(self):
        png = make_png(self.dir / "big.png", 3200, 1600)
        page = render_pages(png)["pages"][0]
        self.assertEqual((page["width_px"], page["height_px"]), (1600, 800))

    def test_office_rejected(self):
        with self.assertRaises(UnsupportedPagesFormat):
            render_pages(self.dir / "x.docx")


if __name__ == "__main__":
    unittest.main()
