"""The SQLite history store: documents saved once by content, runs with their
outputs, listing, deleting and per-parser stats. Each test uses its own
temporary data folder."""

import hashlib
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from backend import history
from backend.boxes import finest_level_count
from tests.helpers import pdf_bytes

SUMMARY_KEYS = ["id", "created_at", "document_id", "filename", "extension", "parser_id", "parser_name",
                "status", "error", "latency_seconds", "cold_start", "output_characters", "table_count",
                "box_count", "box_level"]


def box(level, kind="text"):
    return {"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.2, "kind": kind, "level": level, "text": "x"}


class HistoryTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_DATA_DIR": str(self.tmp / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def pdf(self, name="src.pdf", size=(612, 792)) -> Path:
        path = self.tmp / name
        path.write_bytes(pdf_bytes([size]))
        return path

    def run_on(self, document_id, *, parser="liteparse", status="success", latency=1.0, cold=False,
               filename="a.pdf", markdown="# Hi", boxes=None):
        return history.record_run(
            document_id, filename, parser, parser.title(),
            status=status, error=None if status == "success" else "RuntimeError: boom",
            latency_seconds=latency, cold_start=cold, markdown=markdown,
            boxes=boxes or [], boxes_note=None, table_count=0,
        )


class FinestLevelTests(unittest.TestCase):
    def test_finest_level_count(self):
        self.assertEqual(finest_level_count([box("block"), box("block"), box("line"), box("line"), box("line")]),
                         ("line", 3))
        self.assertEqual(finest_level_count([]), (None, 0))


class DocumentTests(HistoryTestCase):
    def test_store_document_dedupes_by_content(self):
        source = self.pdf()
        first = history.store_document(source, "a.pdf", ".pdf")
        second = history.store_document(source, "b.pdf", ".pdf")
        self.assertEqual(first, second)
        self.assertEqual(first, hashlib.sha256(source.read_bytes()).hexdigest())
        stored = history.data_dir() / "documents" / f"{first}.pdf"
        self.assertEqual(stored.read_bytes(), source.read_bytes())
        document = history.get_document(first)
        self.assertEqual(document["filename"], "b.pdf")
        self.assertEqual(document["page_count"], 1)


class RunTests(HistoryTestCase):
    def test_record_and_get_run_round_trip(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        boxes = [box("block"), box("block"), box("word"), box("word"), box("word")]
        run_id = self.run_on(document_id, boxes=boxes)
        run = history.get_run(run_id)
        self.assertEqual(run["output_markdown"], "# Hi")
        self.assertEqual(run["boxes"], boxes)
        self.assertEqual((run["box_count"], run["box_level"]), (3, "word"))
        self.assertEqual(run["box_levels"], ["block", "word"])
        self.assertEqual(run["output_characters"], 4)
        self.assertEqual((run["run_id"], run["id"], run["format"]), (run_id, run_id, ".pdf"))
        self.assertIsNone(history.get_run(999))

    def test_list_runs_filters_sort_and_paging(self):
        doc_a = history.store_document(self.pdf("a.pdf"), "a.pdf", ".pdf")
        doc_b = history.store_document(self.pdf("b.pdf", (500, 500)), "B.pdf", ".pdf")
        ids = [
            self.run_on(doc_a, parser="liteparse", latency=3.0),
            self.run_on(doc_a, parser="docling", latency=1.0),
            self.run_on(doc_b, parser="liteparse", status="failed", latency=None, filename="B.pdf"),
            self.run_on(doc_b, parser="docling", latency=2.0, filename="B.pdf"),
            self.run_on(doc_a, parser="liteparse", latency=5.0),
        ]

        def listed(**filters):
            return [run["id"] for run in history.list_runs(**filters)[0]]

        self.assertEqual(sorted(listed(parser="liteparse")), [ids[0], ids[2], ids[4]])
        self.assertEqual(listed(status="failed"), [ids[2]])
        self.assertEqual(sorted(listed(document=doc_b)), [ids[2], ids[3]])
        self.assertEqual(sorted(listed(q="b.P")), [ids[2], ids[3]])
        runs, _ = history.list_runs(status="success", sort="latency", order="asc")
        self.assertEqual([run["latency_seconds"] for run in runs], [1.0, 2.0, 3.0, 5.0])
        runs, total = history.list_runs(limit=2, offset=2)
        self.assertEqual(([run["id"] for run in runs], total), ([ids[2], ids[1]], 5))
        self.assertEqual(list(runs[0].keys()), SUMMARY_KEYS)
        with self.assertRaises(ValueError):
            history.list_runs(sort="nope")

    def test_delete_last_run_removes_document(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        stored = history.document_path(document_id)
        first, second = self.run_on(document_id), self.run_on(document_id)
        self.assertTrue(history.delete_run(first))
        self.assertIsNotNone(history.get_document(document_id))
        self.assertTrue(history.delete_run(second))
        self.assertIsNone(history.get_document(document_id))
        self.assertFalse(stored.exists())
        self.assertFalse(history.delete_run(999))

    def test_delete_document_removes_runs_and_file(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        stored = history.document_path(document_id)
        self.run_on(document_id)
        self.run_on(document_id)
        self.assertTrue(history.delete_document(document_id))
        self.assertIsNone(history.get_document(document_id))
        self.assertEqual(history.list_runs()[1], 0)
        self.assertFalse(stored.exists())
        self.assertFalse(history.delete_document(document_id))

    def test_parser_stats_excludes_cold_and_failed_from_median(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        self.run_on(document_id, latency=1.0)
        self.run_on(document_id, latency=3.0)
        self.run_on(document_id, latency=100.0, cold=True)
        self.run_on(document_id, status="failed", latency=None)
        stats = history.parser_stats()["liteparse"]
        self.assertEqual((stats["runs"], stats["successes"], stats["failures"]), (4, 3, 1))
        self.assertEqual(stats["median_warm_latency_seconds"], 2.0)
        self.assertIsNotNone(stats["last_run_at"])

    def test_runs_csv_has_header_and_rows(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        self.run_on(document_id)
        self.run_on(document_id, parser="docling")
        lines = history.runs_csv().splitlines()
        self.assertEqual(lines[0], ",".join(SUMMARY_KEYS))
        self.assertEqual(len(lines), 3)

    def test_concurrent_record_run(self):
        document_id = history.store_document(self.pdf(), "a.pdf", ".pdf")
        errors = []

        def worker():
            try:
                for _ in range(20):
                    self.run_on(document_id)
            except Exception as exc:  # noqa: BLE001 - the test reports any failure
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(history.list_runs(limit=200)[1], 40)

    def test_concurrent_saves_of_a_new_document(self):
        # Compare finishing two parsers at once on a document not stored yet:
        # both saves must land, with one intact copy and no temp files left.
        threads_per_trial = 4
        for trial in range(5):
            source = self.tmp / f"new{trial}.pdf"
            source.write_bytes(os.urandom(2 * 1024 * 1024))
            barrier = threading.Barrier(threads_per_trial)
            errors, document_ids = [], []

            def worker():
                try:
                    barrier.wait()
                    document_id = history.store_document(source, source.name, ".pdf")
                    document_ids.append(document_id)
                    self.run_on(document_id, filename=source.name)
                except Exception as exc:  # noqa: BLE001 - the test reports any failure
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(threads_per_trial)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [], f"trial {trial}")
            self.assertEqual(len(set(document_ids)), 1)
            document = history.get_document(document_ids[0])
            self.assertEqual((document["run_count"], document["size_bytes"]), (threads_per_trial, 2 * 1024 * 1024))
            self.assertEqual(history.document_path(document_ids[0]).read_bytes(), source.read_bytes())
        self.assertEqual(list((self.tmp / "data" / "documents").glob("*.part")), [])


if __name__ == "__main__":
    unittest.main()
