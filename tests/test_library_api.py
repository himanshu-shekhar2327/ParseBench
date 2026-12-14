"""The runs and documents endpoints, with data seeded straight into the
history store (no parsing)."""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image

from backend import history
from backend.main import app
from tests.helpers import pdf_bytes

MISSING_COPY = "The stored copy of this document is missing."
BOX = {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2, "kind": "title", "level": "block", "text": "Hi"}


class LibraryApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": str(self.tmp / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def store(self, name="a.pdf", data=None) -> str:
        source = self.tmp / f"source{Path(name).suffix}"
        source.write_bytes(pdf_bytes([(612, 792)]) if data is None else data)
        self.source_bytes = source.read_bytes()
        return history.store_document(source, name, Path(name).suffix)

    def run_on(self, document_id, parser="liteparse", filename="a.pdf", boxes=None, status="success",
               latency=1.0, table_count=0):
        return history.record_run(
            document_id, filename, parser, parser.title(), status=status, error=None,
            latency_seconds=latency, cold_start=False, markdown="# Hi", boxes=[BOX] if boxes is None else boxes,
            boxes_note=None, table_count=table_count,
        )


class RunsEndpointTests(LibraryApiTestCase):
    def test_list_runs_and_filters(self):
        document_id = self.store()
        self.run_on(document_id, "liteparse")
        self.run_on(document_id, "docling")
        body = self.client.get("/api/runs", params={"parser": "docling"}).json()
        self.assertEqual((len(body["runs"]), body["total"]), (1, 1))
        self.assertEqual(body["runs"][0]["parser_id"], "docling")
        r = self.client.get("/api/runs", params={"sort": "bogus"})
        self.assertEqual((r.status_code, r.json()["detail"]), (400, "Unknown sort."))

    def test_run_detail_and_delete(self):
        run_id = self.run_on(self.store())
        body = self.client.get(f"/api/runs/{run_id}").json()
        self.assertEqual((body["output_markdown"], body["boxes"]), ("# Hi", [BOX]))
        self.assertEqual(self.client.delete(f"/api/runs/{run_id}").status_code, 204)
        r = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "Run not found."))
        self.assertEqual(self.client.delete(f"/api/runs/{run_id}").status_code, 404)

    def test_export_csv_route_not_captured_by_id(self):
        self.run_on(self.store())
        r = self.client.get("/api/runs/export.csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-type"].startswith("text/csv"))
        self.assertIn('filename="parsebench-runs.csv"', r.headers["content-disposition"])
        self.assertTrue(r.text.startswith("id,created_at,document_id"))


class DocumentsEndpointTests(LibraryApiTestCase):
    def test_documents_list_and_detail(self):
        document_id = self.store()
        first, second = self.run_on(document_id), self.run_on(document_id, "docling")
        body = self.client.get("/api/documents").json()
        self.assertEqual(body["total_bytes"], len(self.source_bytes))
        self.assertEqual([d["id"] for d in body["documents"]], [document_id])
        detail = self.client.get(f"/api/documents/{document_id}").json()
        self.assertEqual([run["id"] for run in detail["runs"]], [second, first])
        r = self.client.get("/api/documents/nope")
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "Document not found."))

    def test_document_file_and_pages_and_thumbnail(self):
        document_id = self.store()
        self.run_on(document_id)
        self.assertEqual(self.client.get(f"/api/documents/{document_id}/file").content, self.source_bytes)
        self.assertEqual(self.client.get(f"/api/documents/{document_id}/pages").json()["page_count"], 1)
        r = self.client.get(f"/api/documents/{document_id}/thumbnail")
        self.assertEqual(r.headers["content-type"], "image/jpeg")
        self.assertTrue(r.content.startswith(b"\xff\xd8"))
        self.assertEqual(max(Image.open(io.BytesIO(r.content)).size), 320)

    def test_docx_pages_and_thumbnail_are_415(self):
        document_id = self.store("a.docx", b"PK fake")
        self.run_on(document_id, filename="a.docx")
        for suffix in ("pages", "thumbnail"):
            r = self.client.get(f"/api/documents/{document_id}/{suffix}")
            self.assertEqual((r.status_code, r.json()["detail"]), (415, "Bounding boxes need a PDF or image."))

    def test_missing_stored_copy_is_404(self):
        document_id = self.store()
        self.run_on(document_id)
        history.document_path(document_id).unlink()
        for suffix in ("file", "pages", "thumbnail"):
            r = self.client.get(f"/api/documents/{document_id}/{suffix}")
            self.assertEqual((r.status_code, r.json()["detail"]), (404, MISSING_COPY), suffix)

    def test_download_non_ascii_filename(self):
        document_id = self.store("facture été.pdf")
        self.run_on(document_id, filename="facture été.pdf")
        r = self.client.get(f"/api/documents/{document_id}/file")
        self.assertEqual(r.status_code, 200)
        self.assertIn("filename*=utf-8''facture%20%C3%A9t%C3%A9.pdf", r.headers["content-disposition"])

    def test_delete_document(self):
        document_id = self.store()
        self.run_on(document_id)
        stored = history.document_path(document_id)
        self.assertEqual(self.client.delete(f"/api/documents/{document_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/documents/{document_id}").status_code, 404)
        self.assertFalse(stored.exists())
        self.assertEqual(self.client.delete(f"/api/documents/{document_id}").status_code, 404)


def text_boxes(text, y=0.1):
    """A block and its words on page 1."""
    boxes = [{"page": 1, "x0": 0.05, "y0": y, "x1": 0.95, "y1": y + 0.03, "kind": "text", "level": "block", "text": text}]
    for i, word in enumerate(text.split()):
        x0 = 0.1 + i * 0.08
        boxes.append({"page": 1, "x0": x0, "y0": y + 0.005, "x1": x0 + 0.07, "y1": y + 0.025,
                      "kind": "text", "level": "word", "text": word})
    return boxes


class AgreementEndpointTests(LibraryApiTestCase):
    BAD_LIST = "Pass 2 to 4 different run ids, like runs=12,13."

    def test_agreement_for_two_runs(self):
        document_id = self.store()
        first = self.run_on(document_id, "liteparse", boxes=text_boxes("Total 4,520.00"))
        second = self.run_on(document_id, "azure", boxes=text_boxes("Total 4,620.00"))
        r = self.client.get("/api/agreement", params={"runs": f"{first},{second}"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["document_id"], document_id)
        self.assertEqual([run["run_id"] for run in body["runs"]], [first, second])
        self.assertEqual(body["runs"][0]["regions"][0]["status"], "disagree")
        self.assertEqual(body["note"], "Agreement means the parsers read the same text, not that the text is right.")

    def test_bad_run_lists_are_400(self):
        document_id = self.store()
        a, b = self.run_on(document_id), self.run_on(document_id, "azure")
        for runs in ("", f"{a}", "1,2,3,4,5", "a,b", f"{a},{a}"):
            r = self.client.get("/api/agreement", params={"runs": runs})
            self.assertEqual((r.status_code, r.json()["detail"]), (400, self.BAD_LIST), runs)
        self.assertEqual(self.client.get("/api/agreement", params={"runs": f"{a}, {b}"}).status_code, 200)

    def test_missing_run_is_404(self):
        a = self.run_on(self.store())
        r = self.client.get("/api/agreement", params={"runs": f"{a},999"})
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "Run 999 not found."))

    def test_runs_of_different_documents_are_400(self):
        a = self.run_on(self.store("a.pdf"))
        b = self.run_on(self.store("b.pdf", data=pdf_bytes([(500, 500)])), filename="b.pdf")
        r = self.client.get("/api/agreement", params={"runs": f"{a},{b}"})
        self.assertEqual((r.status_code, r.json()["detail"]), (400, "These runs are of different documents."))


class RecommendationEndpointTests(LibraryApiTestCase):
    def test_recommendation_for_two_runs(self):
        document_id = self.store()
        self.run_on(document_id, "liteparse", boxes=text_boxes("Invoice number 42"), latency=1.0)
        self.run_on(document_id, "azure", boxes=text_boxes("Invoice number 42"), latency=3.0)
        r = self.client.get(f"/api/documents/{document_id}/recommendation")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual([row["parser_id"] for row in body["rows"]], ["liteparse", "azure"])
        self.assertEqual([row["agreement"] for row in body["rows"]], [1.0, 1.0])
        self.assertEqual(body["doctype"], {"type": "digital", "pages": 1, "scanned_pages": 0})
        self.assertIsNone(body["verdict"]["parser_id"])
        self.assertIn("read this document the same way (100% agreement)", body["verdict"]["headline"])

    def test_unknown_document_is_404(self):
        r = self.client.get("/api/documents/nope/recommendation")
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "Document not found."))


if __name__ == "__main__":
    unittest.main()
