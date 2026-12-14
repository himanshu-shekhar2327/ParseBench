"""Sample documents from documents/ and the parser status endpoint."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import history, samples
from backend.main import app
from tests.helpers import pdf_bytes


class SamplesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        folder = self.tmp / "documents"
        (folder / "digital_pdf").mkdir(parents=True)
        self.pdf = folder / "digital_pdf" / "a.pdf"
        self.pdf.write_bytes(pdf_bytes([(612, 792)]))
        (folder / "notes.xyz").write_text("not a document")
        manifest = self.tmp / "manifest.csv"
        manifest.write_text("document_id,relative_path,extension,category,size_bytes\n"
                            "DOC-1,digital_pdf/a.pdf,.pdf,research_pdf,1\n")
        (self.tmp / ".env").write_text("SECRET=1")
        for patcher in (
            mock.patch.object(samples, "SAMPLES_DIR", folder),
            mock.patch.object(samples, "MANIFEST", manifest),
            mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": str(self.tmp / "data")}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def test_list_samples_with_category_and_library_flag(self):
        listed = self.client.get("/api/samples").json()["samples"]
        self.assertEqual(len(listed), 1)
        sample = listed[0]
        self.assertEqual((sample["path"], sample["filename"], sample["extension"]),
                         ("digital_pdf/a.pdf", "a.pdf", ".pdf"))
        self.assertEqual(sample["category"], "research_pdf")
        self.assertEqual(sample["size_bytes"], self.pdf.stat().st_size)
        self.assertIs(sample["in_library"], False)
        history.store_document(self.pdf, "a.pdf", ".pdf")
        self.assertIs(self.client.get("/api/samples").json()["samples"][0]["in_library"], True)

    def test_sample_file_download(self):
        r = self.client.get("/api/samples/file", params={"path": "digital_pdf/a.pdf"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, self.pdf.read_bytes())

    def test_sample_path_traversal_rejected(self):
        for path in ("../.env", "/etc/passwd", "digital_pdf"):
            r = self.client.get("/api/samples/file", params={"path": path})
            self.assertEqual((r.status_code, r.json()["detail"]), (400, "Not a sample document."), path)

    def test_missing_samples_folder_lists_nothing(self):
        with mock.patch.object(samples, "SAMPLES_DIR", self.tmp / "nope"):
            self.assertEqual(samples.list_samples(), [])


class ParserStatusTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": tempfile.mkdtemp()})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def parsers(self):
        response = self.client.get("/api/parsers")
        return response, {p["id"]: p for p in response.json()["parsers"]}

    def test_parsers_configured_follows_env(self):
        env = {"LLAMA_CLOUD_API_KEY": "secret-123",
               "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT": "", "AZURE_DOCUMENT_INTELLIGENCE_KEY": ""}
        with mock.patch.dict(os.environ, env):
            response, by_id = self.parsers()
        self.assertEqual(by_id["llamaparse"]["missing_env"], [])
        self.assertEqual(by_id["azure"]["missing_env"],
                         ["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "AZURE_DOCUMENT_INTELLIGENCE_KEY"])
        self.assertIs(by_id["azure"]["configured"], False)
        self.assertIs(by_id["liteparse"]["configured"], True)
        self.assertEqual(by_id["liteparse"]["box_levels"], ["block", "line", "word"])
        self.assertEqual(by_id["docling"]["box_levels"], ["block"])
        self.assertNotIn("secret-123", response.text)
        self.assertNotIn("required_env", by_id["azure"])
        self.assertNotIn("module", by_id["azure"])

    def test_parsers_include_stats(self):
        source = Path(tempfile.mkdtemp()) / "a.pdf"
        source.write_bytes(pdf_bytes([(612, 792)]))
        document_id = history.store_document(source, "a.pdf", ".pdf")
        history.record_run(document_id, "a.pdf", "liteparse", "LiteParse", status="success", error=None,
                           latency_seconds=0.5, cold_start=False, markdown="# Hi", boxes=[],
                           boxes_note=None, table_count=0)
        _, by_id = self.parsers()
        self.assertEqual(by_id["liteparse"]["stats"]["runs"], 1)
        self.assertEqual(by_id["liteparse"]["stats"]["median_warm_latency_seconds"], 0.5)
        self.assertEqual(by_id["docling"]["stats"]["runs"], 0)
        self.assertIsNone(by_id["docling"]["stats"]["median_warm_latency_seconds"])


if __name__ == "__main__":
    unittest.main()
