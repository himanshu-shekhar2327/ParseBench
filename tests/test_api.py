"""API behaviour of the parse and pages endpoints, with the real parsers
replaced by fakes (no parser models, no API keys, no cloud calls)."""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import history, parser_runs
from backend.main import app
from tests.helpers import pdf_bytes

PDF = pdf_bytes([(612, 792)])
BLOCK = {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2, "kind": "title", "level": "block", "text": "Hi"}
LINE = {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.2, "kind": "text", "level": "line", "text": "Hi"}

PARTIAL_NOTE = ("Docling stopped at the 10-minute limit after 6 of 40 pages. "
                "The output covers those pages only.")

OLD_FIELDS = ("status", "parser_id", "parser_name", "filename", "format", "input_bytes",
              "latency_seconds", "output_bytes", "output_characters", "output_markdown", "metrics_note")


def fake_output(**overrides):
    output = {"markdown": "# Hi", "boxes": [BLOCK, LINE], "table_count": 1,
              "boxes_note": None, "cold_start": True, "partial_note": None}
    output.update(overrides)
    return lambda path: dict(output)


class ParseEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_parse_keeps_old_fields_and_adds_box_fields(self):
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"liteparse": fake_output()}):
            r = self.client.post("/api/parse/liteparse", files={"file": ("a.pdf", PDF, "application/pdf")})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        for key in OLD_FIELDS:
            self.assertIn(key, body)
        self.assertEqual(body["output_markdown"], "# Hi")
        self.assertEqual(body["boxes"], [BLOCK, LINE])
        self.assertEqual(body["box_levels"], ["block", "line"])
        self.assertEqual((body["table_count"], body["cold_start"], body["boxes_note"]), (1, True, None))

    def test_docx_gets_empty_boxes_and_note(self):
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"liteparse": fake_output()}):
            r = self.client.post("/api/parse/liteparse",
                                 files={"file": ("a.docx", b"PK fake docx", "application/octet-stream")})
        body = r.json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual((body["boxes"], body["box_levels"]), ([], []))
        self.assertEqual(body["boxes_note"], "Bounding boxes need a PDF or image.")
        self.assertEqual(body["output_markdown"], "# Hi")

    def test_parser_error_maps_to_502(self):
        def broken(path):
            raise RuntimeError("boom")
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"docling": broken}):
            r = self.client.post("/api/parse/docling", files={"file": ("a.pdf", PDF, "application/pdf")})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["detail"], "RuntimeError: boom")

    def test_parser_timeout_maps_to_504(self):
        def stuck(path):
            raise parser_runs.ParserTimeout("LiteParse took longer than 10 minutes and was stopped.")
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"liteparse": stuck}):
            r = self.client.post("/api/parse/liteparse", files={"file": ("a.pdf", PDF, "application/pdf")})
        self.assertEqual(r.status_code, 504)
        self.assertEqual(r.json()["detail"], "LiteParse took longer than 10 minutes and was stopped.")


class PagesEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_pdf_renders(self):
        r = self.client.post("/api/pages", files={"file": ("a.pdf", PDF, "application/pdf")})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["page_count"], len(r.json()["pages"])), (1, 1))

    def test_office_format_rejected(self):
        r = self.client.post("/api/pages", files={"file": ("a.xlsx", b"PK", "application/octet-stream")})
        self.assertEqual((r.status_code, r.json()["detail"]), (415, "Bounding boxes need a PDF or image."))

    def test_corrupt_pdf_is_422(self):
        r = self.client.post("/api/pages", files={"file": ("a.pdf", b"not a pdf", "application/pdf")})
        self.assertEqual(r.status_code, 422)
        self.assertTrue(r.json()["detail"].startswith("Could not render this file:"))

    def test_empty_file_is_400(self):
        r = self.client.post("/api/pages", files={"file": ("a.pdf", b"", "application/pdf")})
        self.assertEqual(r.status_code, 400)


class RunParserLockTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        handle.write(PDF)
        handle.close()
        self.path = Path(handle.name)
        self.addCleanup(self.path.unlink)

    def test_local_parsers_never_overlap(self):
        intervals = {}

        def slow(name):
            def run(path):
                start = time.perf_counter()
                time.sleep(0.2)
                intervals[name] = (start, time.perf_counter())
                return fake_output()(path)
            return run

        latencies = {}

        def call(parser_id):
            _, latencies[parser_id] = parser_runs.run_parser(parser_id, self.path)

        fakes = {"liteparse": slow("liteparse"), "docling": slow("docling")}
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, fakes):
            threads = [threading.Thread(target=call, args=(p,)) for p in fakes]
            for t in threads:
                t.start()
            for t in threads:
                t.join(5)

        (a_start, a_end), (b_start, b_end) = sorted(intervals.values())
        self.assertGreaterEqual(b_start, a_end)
        self.assertTrue(all(latency < 0.35 for latency in latencies.values()), latencies)

    def test_cloud_parser_not_blocked_by_local_lock(self):
        done = threading.Event()

        def call():
            parser_runs.run_parser("llamaparse", self.path)
            done.set()

        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"llamaparse": fake_output(cold_start=False)}):
            with parser_runs.LOCAL_PARSER_LOCK:
                thread = threading.Thread(target=call)
                thread.start()
                self.assertTrue(done.wait(2), "cloud parser waited for the local-parser lock")
            thread.join(2)


class RunSavingTests(unittest.TestCase):
    """Every parse is saved with its document; rejected uploads are not."""

    def setUp(self):
        self.client = TestClient(app)
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": tempfile.mkdtemp()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, parser_id="liteparse", name="a.pdf", data=PDF, fake=None):
        with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {parser_id: fake or fake_output()}):
            return self.client.post(f"/api/parse/{parser_id}", files={"file": (name, data, "application/pdf")})

    def test_success_is_saved(self):
        body = self.post().json()
        self.assertIsInstance(body["run_id"], int)
        self.assertEqual(len(body["document_id"]), 64)
        self.assertEqual(history.get_run(body["run_id"])["output_markdown"], "# Hi")

    def test_parser_error_is_saved_as_failed(self):
        def broken(path):
            raise RuntimeError("boom")
        r = self.post("docling", fake=broken)
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["detail"], "RuntimeError: boom")
        run = history.get_run(r.json()["run_id"])
        self.assertEqual((run["status"], run["error"]), ("failed", "RuntimeError: boom"))
        self.assertIsNone(run["latency_seconds"])

    def test_timeout_is_saved_as_timeout(self):
        def stuck(path):
            raise parser_runs.ParserTimeout("LiteParse took longer than 10 minutes and was stopped.")
        r = self.post(fake=stuck)
        self.assertEqual(r.status_code, 504)
        self.assertEqual(history.get_run(r.json()["run_id"])["status"], "timeout")

    def test_complete_run_is_success(self):
        body = self.post().json()
        self.assertEqual((body["status"], body["error"]), ("success", None))
        self.assertEqual(history.get_run(body["run_id"])["status"], "success")

    def test_partial_run_returns_200_with_note(self):
        r = self.post("docling", fake=fake_output(partial_note=PARTIAL_NOTE))
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual((body["status"], body["error"]), ("partial", PARTIAL_NOTE))
        self.assertEqual(body["output_markdown"], "# Hi")
        self.assertEqual(body["boxes"], [BLOCK, LINE])

    def test_partial_run_is_saved_with_output(self):
        body = self.post("docling", fake=fake_output(partial_note=PARTIAL_NOTE)).json()
        run = history.get_run(body["run_id"])
        self.assertEqual((run["status"], run["error"]), ("partial", PARTIAL_NOTE))
        self.assertEqual(run["output_markdown"], "# Hi")
        self.assertEqual(run["boxes"], [BLOCK, LINE])
        self.assertIsNotNone(run["latency_seconds"])

    def test_rejected_requests_are_not_saved(self):
        self.assertEqual(self.post("nope").status_code, 404)
        self.assertEqual(self.post(name="a.exe").status_code, 415)
        self.assertEqual(self.post(data=b"").status_code, 400)
        with mock.patch("backend.main.MAX_FILE_BYTES", 10):
            self.assertEqual(self.post().status_code, 413)
        self.assertEqual(history.list_runs()[1], 0)

    def test_save_failure_still_returns_result(self):
        with mock.patch("backend.history.record_run", side_effect=OSError("disk full")),                 self.assertLogs("backend.main", "ERROR") as logs:
            r = self.post()
        self.assertIn("Could not save the liteparse run of a.pdf", logs.output[0])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["output_markdown"], "# Hi")
        self.assertIsNone(r.json()["run_id"])

    def test_same_file_two_names_one_document(self):
        first, second = self.post(name="a.pdf").json(), self.post(name="b.pdf").json()
        self.assertEqual(first["document_id"], second["document_id"])
        self.assertNotEqual(first["run_id"], second["run_id"])

    def test_cors_allows_delete(self):
        r = self.client.options("/api/runs/1", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("DELETE", r.headers["access-control-allow-methods"])


if __name__ == "__main__":
    unittest.main()
