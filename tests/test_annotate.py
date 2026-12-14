"""Bounding-box downloads: drawing boxes on pages, the ZIP and PDF packages,
and the /api/runs/{id}/annotated endpoint (data seeded straight into history)."""

import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import pypdfium2
from fastapi.testclient import TestClient
from PIL import Image

from backend import history
from backend.annotate import annotated_pdf, annotated_zip, draw_agreement, draw_boxes
from backend.main import app
from tests.helpers import make_pdf, pdf_bytes

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def box(x0, y0, x1, y1, kind="text", level="block", page=1):
    return {"page": page, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "kind": kind, "level": level, "text": ""}


class DrawBoxesTests(unittest.TestCase):
    def test_draw_black_outline(self):
        image = Image.new("RGB", (200, 200), "white")
        drawn = draw_boxes(image, [box(0.25, 0.25, 0.75, 0.75)], "black")
        self.assertEqual(drawn.getpixel((50, 100)), BLACK)
        self.assertEqual(drawn.getpixel((100, 100)), WHITE)
        self.assertEqual(drawn.mode, "RGB")
        self.assertEqual(image.getpixel((50, 100)), WHITE)  # a new image; the page is untouched

    def test_draw_kind_uses_kind_colour(self):
        image = Image.new("RGB", (200, 200), "white")
        drawn = draw_boxes(image, [box(0.25, 0.25, 0.75, 0.75, kind="table")], "kind")
        self.assertEqual(drawn.getpixel((50, 100)), (0x10, 0xB9, 0x81))
        inside = drawn.getpixel((100, 100))
        self.assertNotEqual(inside, WHITE)  # the 12 % tint
        self.assertGreater(min(inside), 200)

    def test_draw_agreement_colours(self):
        image = Image.new("RGB", (200, 200), "white")
        boxes = [box(0.1, 0.1, 0.4, 0.4), box(0.6, 0.6, 0.9, 0.9), box(0.1, 0.6, 0.4, 0.9)]
        drawn = draw_agreement(image, boxes, {0: "agree", 1: "disagree"})
        self.assertEqual(drawn.getpixel((20, 50)), (0x10, 0xB9, 0x81))   # agree: green
        self.assertEqual(drawn.getpixel((120, 150)), (0xEF, 0x44, 0x44))  # disagree: red
        self.assertEqual(drawn.getpixel((20, 150)), (0x94, 0xA3, 0xB8))   # no status: grey
        self.assertEqual(image.getpixel((20, 50)), WHITE)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.pdf = make_pdf(Path(tempfile.mkdtemp()) / "two.pdf", [(612, 792), (612, 792)])

    def test_zip_names_match_deliverable(self):
        archive = zipfile.ZipFile(io.BytesIO(annotated_zip(self.pdf, [box(0.1, 0.1, 0.5, 0.5)], "black")))
        self.assertEqual(
            sorted(archive.namelist()),
            ["page_0001.png", "page_0001_bbox.png", "page_0002.png", "page_0002_bbox.png"],
        )
        clean = Image.open(io.BytesIO(archive.read("page_0001.png")))
        boxed = Image.open(io.BytesIO(archive.read("page_0001_bbox.png")))
        edge = (round(0.1 * clean.width), round(0.3 * clean.height))
        self.assertEqual((clean.convert("RGB").getpixel(edge), boxed.convert("RGB").getpixel(edge)), (WHITE, BLACK))

    def test_pdf_has_one_page_per_page(self):
        self.assertEqual(len(pypdfium2.PdfDocument(annotated_pdf(self.pdf, [], "black"))), 2)

    def test_max_pages_caps_the_package(self):
        archive = zipfile.ZipFile(io.BytesIO(annotated_zip(self.pdf, [], "black", max_pages=1)))
        self.assertEqual(sorted(archive.namelist()), ["page_0001.png", "page_0001_bbox.png"])


class AnnotatedEndpointTests(unittest.TestCase):
    BLOCK = box(0.1, 0.1, 0.4, 0.2, kind="title", level="block")
    WORD = box(0.5, 0.5, 0.7, 0.6, kind="text", level="word")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": str(self.tmp / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def seed(self, name="a.pdf", data=None, boxes=None):
        source = self.tmp / f"source{Path(name).suffix}"
        source.write_bytes(pdf_bytes([(612, 792)]) if data is None else data)
        self.document_id = history.store_document(source, name, Path(name).suffix)
        return history.record_run(
            self.document_id, name, "liteparse", "LiteParse", status="success", error=None,
            latency_seconds=1.0, cold_start=False, markdown="# Hi",
            boxes=[self.BLOCK, self.WORD] if boxes is None else boxes, boxes_note=None, table_count=0,
        )

    def bbox_page(self, run_id, **params):
        r = self.client.get(f"/api/runs/{run_id}/annotated", params={"format": "zip", **params})
        self.assertEqual(r.status_code, 200, r.text)
        return r, Image.open(io.BytesIO(zipfile.ZipFile(io.BytesIO(r.content)).read("page_0001_bbox.png"))).convert("RGB")

    @staticmethod
    def edge(image, b):
        return image.getpixel((round(b["x0"] * image.width), round((b["y0"] + b["y1"]) / 2 * image.height)))

    def test_endpoint_zip_filters_level_and_kinds(self):
        run_id = self.seed()
        r, page = self.bbox_page(run_id, level="word")
        self.assertEqual((self.edge(page, self.WORD), self.edge(page, self.BLOCK)), (BLACK, WHITE))
        self.assertEqual(r.headers["content-type"], "application/zip")
        self.assertEqual(r.headers["content-disposition"], 'attachment; filename="a-liteparse-bbox.zip"')

        _, page = self.bbox_page(run_id, level="word", hide="text")
        self.assertEqual(self.edge(page, self.WORD), WHITE)

        _, page = self.bbox_page(run_id)  # default: the run's coarsest level
        self.assertEqual((self.edge(page, self.WORD), self.edge(page, self.BLOCK)), (WHITE, BLACK))

    def test_endpoint_pdf(self):
        run_id = self.seed()
        r = self.client.get(f"/api/runs/{run_id}/annotated", params={"format": "pdf", "style": "kind"})
        self.assertEqual((r.status_code, r.headers["content-type"]), (200, "application/pdf"))
        self.assertEqual(r.headers["content-disposition"], 'attachment; filename="a-liteparse-bbox.pdf"')
        self.assertEqual(len(pypdfium2.PdfDocument(r.content)), 1)

    def test_non_ascii_filename_is_encoded(self):
        run_id = self.seed(name="faktura č.pdf")
        r = self.client.get(f"/api/runs/{run_id}/annotated", params={"format": "zip"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-disposition"], "attachment; filename*=utf-8''faktura%20%C4%8D-liteparse-bbox.zip")

    def test_endpoint_errors(self):
        def get(run_id, **params):
            r = self.client.get(f"/api/runs/{run_id}/annotated", params={"format": "zip", **params})
            return r.status_code, r.json()["detail"]

        self.assertEqual(get(999), (404, "Run not found."))
        run_id = self.seed()
        self.assertEqual(get(run_id, format="gif"), (400, "Unknown format."))
        self.assertEqual(get(run_id, style="red"), (400, "Unknown style."))
        self.assertEqual(get(run_id, level="page"), (400, "Unknown level."))
        history.document_path(self.document_id).unlink()
        self.assertEqual(get(run_id), (404, "The stored copy of this document is missing."))
        docx_run = self.seed(name="b.docx", data=b"PK\x03\x04 not really a docx", boxes=[])
        self.assertEqual(get(docx_run), (415, "Bounding boxes need a PDF or image."))


if __name__ == "__main__":
    unittest.main()
