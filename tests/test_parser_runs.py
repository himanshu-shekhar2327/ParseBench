"""Behaviour of the local-parser wrappers in backend.parser_runs, with the real
LiteParse and Docling replaced by small fakes (no models are loaded)."""

import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from liteparse import ParseTimeoutError

from backend import parser_runs

REPO_ROOT = Path(__file__).resolve().parents[1]


class FakeConverter:
    """Loads a pipeline per file format on first use, like Docling's
    DocumentConverter, which fills initialized_pipelines inside convert()."""

    def __init__(self):
        self.initialized_pipelines = {}

    def convert(self, path):
        self.initialized_pipelines.setdefault(Path(path).suffix, object())
        return SimpleNamespace(document=SimpleNamespace(export_to_markdown=lambda: ""))


class OldFakeConverter:
    """A converter without initialized_pipelines (other Docling versions)."""

    def convert(self, path):
        return SimpleNamespace(document=SimpleNamespace(export_to_markdown=lambda: ""))


class LocalParserTestCase(unittest.TestCase):
    def setUp(self):
        saved = dict(parser_runs._instances)
        parser_runs._instances.clear()
        self.addCleanup(parser_runs._instances.update, saved)
        self.addCleanup(parser_runs._instances.clear)
        for name, value in (("boxes_from_docling", []), ("docling_table_count", 0),
                            ("boxes_from_liteparse", []), ("liteparse_table_count", None)):
            patcher = mock.patch.object(parser_runs, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)


class DoclingColdStartTests(LocalParserTestCase):
    def cold_starts(self, factory, names):
        with mock.patch.object(parser_runs, "_new_docling", factory):
            return [parser_runs.parse_with_docling(Path(name))["cold_start"] for name in names]

    def test_first_run_of_each_format_is_cold(self):
        self.assertEqual(self.cold_starts(FakeConverter, ["a.docx", "b.pdf", "c.pdf"]),
                         [True, True, False])

    def test_without_pipeline_cache_only_the_first_run_is_cold(self):
        self.assertEqual(self.cold_starts(OldFakeConverter, ["a.pdf", "b.pdf"]), [True, False])


class LiteParseTimeoutTests(LocalParserTestCase):
    def test_new_liteparse_bounds_each_parse(self):
        with mock.patch("liteparse.LiteParse") as constructor:
            parser_runs._new_liteparse()
        kwargs = constructor.call_args.kwargs
        self.assertEqual((kwargs["pool_size"], kwargs["parse_timeout"]),
                         (1, parser_runs.LITEPARSE_TIMEOUT_SECONDS))
        self.assertEqual(parser_runs.LITEPARSE_TIMEOUT_SECONDS, 600)
        self.assertTrue(kwargs["extract_blocks"] and kwargs["emit_word_boxes"])

    def test_timeout_becomes_parser_timeout(self):
        def stuck(path):
            raise ParseTimeoutError("parse exceeded 600s", source=str(path), timeout=600)

        parser_runs._instances["liteparse"] = SimpleNamespace(parse=stuck)
        with self.assertRaises(parser_runs.ParserTimeout) as caught:
            parser_runs.parse_with_liteparse(Path("a.pdf"))
        self.assertEqual(str(caught.exception),
                         "LiteParse took longer than 10 minutes and was stopped.")


class ShutdownTests(unittest.TestCase):
    def test_cached_parsers_are_closed_at_exit(self):
        # LiteParse's worker pool aborts the interpreter if it is left for
        # garbage collection at exit, so cached parsers are closed before that.
        script = "\n".join([
            "from types import SimpleNamespace",
            "from backend import parser_runs",
            "parser_runs._instances['liteparse'] = SimpleNamespace(close=lambda: print('closed'))",
            "parser_runs._instances['docling'] = object()",
        ])
        result = subprocess.run([sys.executable, "-c", script], cwd=REPO_ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "closed")


if __name__ == "__main__":
    unittest.main()
