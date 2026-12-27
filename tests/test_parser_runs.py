"""Behaviour of the local-parser wrappers in backend.parser_runs, with the real
LiteParse and Docling replaced by small fakes (no models are loaded)."""

import os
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
                         (1, parser_runs.PARSE_TIME_LIMIT_SECONDS))
        self.assertEqual(parser_runs.PARSE_TIME_LIMIT_SECONDS, 600)
        self.assertTrue(kwargs["extract_blocks"] and kwargs["emit_word_boxes"])

    def test_timeout_becomes_parser_timeout(self):
        def stuck(path):
            raise ParseTimeoutError("parse exceeded 600s", source=str(path), timeout=600)

        parser_runs._instances["liteparse"] = SimpleNamespace(parse=stuck)
        with self.assertRaises(parser_runs.ParserTimeout) as caught:
            parser_runs.parse_with_liteparse(Path("a.pdf"))
        self.assertEqual(str(caught.exception),
                         "LiteParse took longer than 10 minutes and was stopped.")


class LowMemoryTests(LocalParserTestCase):
    """PARSEBENCH_LOW_MEMORY=1 (small hosts such as Render's free plan): the
    LiteParse worker keeps ~190 MB after a big PDF, so it is stopped after
    every run and the next run starts a fresh one."""

    def runs(self, low_memory: str, count: int = 2, parse=None):
        made = []

        def factory():
            worker = SimpleNamespace(closed=0)
            worker.parse = parse or (lambda path: SimpleNamespace(text="hi"))
            worker.close = lambda: setattr(worker, "closed", worker.closed + 1)
            made.append(worker)
            return worker

        cold = []
        with mock.patch.dict(os.environ, {"PARSEBENCH_LOW_MEMORY": low_memory}), \
                mock.patch.object(parser_runs, "_new_liteparse", factory):
            for _ in range(count):
                try:
                    cold.append(parser_runs.run_parser("liteparse", Path("a.pdf"))[0]["cold_start"])
                except RuntimeError:
                    cold.append("failed")
        return made, cold

    def test_low_memory_mode_stops_the_worker_after_each_run(self):
        made, cold = self.runs("1")
        self.assertEqual([worker.closed for worker in made], [1, 1])
        self.assertEqual(cold, [True, True])
        self.assertNotIn("liteparse", parser_runs._instances)

    def test_normally_the_worker_stays_loaded(self):
        for setting in ("", "0", "no"):
            parser_runs._instances.clear()
            made, cold = self.runs(setting)
            self.assertEqual([worker.closed for worker in made], [0], setting)
            self.assertEqual(cold, [True, False], setting)

    def test_low_memory_mode_stops_the_worker_after_a_failed_run_too(self):
        def broken(path):
            raise RuntimeError("bad file")

        made, cold = self.runs("true", count=1, parse=broken)
        self.assertEqual(cold, ["failed"])
        self.assertEqual(made[0].closed, 1)
        self.assertNotIn("liteparse", parser_runs._instances)


def conversion(status, errors):
    """A Docling ConversionResult-like object."""
    document = SimpleNamespace(export_to_markdown=lambda: "# Page 1")
    return SimpleNamespace(document=document, status=status, errors=errors)


def timeout_error(message):
    return SimpleNamespace(category="timeout", error_message=message)


def docling_timeout(done, total, summary=True):
    """Docling's real errors for a page-loop timeout, in Docling's order: one
    per unfinished page, then (normally) the summary with the counts."""
    from docling.datamodel.base_models import DoclingComponentType, ErrorItem, FailureCategory

    errors = [
        ErrorItem(component_type=DoclingComponentType.PIPELINE, module_name="StandardPdfPipeline",
                  error_message="document timeout exceeded", category=FailureCategory.TIMEOUT,
                  page_no=page_no)
        for page_no in range(done + 1, total + 1)
    ]
    if summary:
        errors.append(ErrorItem(
            component_type=DoclingComponentType.PIPELINE, module_name="StandardPdfPipeline",
            error_message=(f"Pipeline stage timeout: processed {done}/{total} pages successfully, "
                           f"{total - done} pages failed or incomplete."),
            category=FailureCategory.TIMEOUT))
    return errors


def reading_order_timeout():
    """Docling's error when only the reading-order step ran past the deadline."""
    from docling.datamodel.base_models import DoclingComponentType, ErrorItem, FailureCategory

    return ErrorItem(
        component_type=DoclingComponentType.DOC_ASSEMBLER, module_name="ReadingOrderModel",
        error_message=("Document processing timeout: reading-order separator extraction exceeded "
                       "its time budget. Pages processed after the budget ran out fall back to the "
                       "pre-separator reading order."),
        category=FailureCategory.TIMEOUT)


class DoclingTimeLimitTests(LocalParserTestCase):
    def note_for(self, result):
        converter = SimpleNamespace(convert=lambda path: result)
        with mock.patch.object(parser_runs, "_new_docling", lambda: converter):
            return parser_runs.parse_with_docling(Path("scan.pdf"))["partial_note"]

    def test_converter_has_document_timeout_for_pdf_and_images(self):
        from docling.datamodel.base_models import InputFormat

        converter = parser_runs._new_docling()
        for input_format in (InputFormat.PDF, InputFormat.IMAGE):
            options = converter.format_to_options[input_format].pipeline_options
            self.assertEqual(options.document_timeout, 600, input_format)

    def test_timeout_returns_partial_note(self):
        note = self.note_for(conversion("partial_success", [timeout_error(
            "Pipeline stage timeout: processed 6/40 pages successfully, "
            "34 pages failed or incomplete.")]))
        self.assertEqual(note, "Docling stopped at the 10-minute limit after 6 of 40 pages. "
                               "The output covers those pages only.")

    def test_real_timeout_errors_give_page_counts(self):
        # Docling lists one error per unfinished page before the summary.
        note = self.note_for(conversion("partial_success", docling_timeout(6, 40)))
        self.assertEqual(note, "Docling stopped at the 10-minute limit after 6 of 40 pages. "
                               "The output covers those pages only.")

    def test_timeout_before_any_page(self):
        note = self.note_for(conversion("partial_success", docling_timeout(0, 12)))
        self.assertIn("after 0 of 12 pages", note)

    def test_timeout_without_counts(self):
        note = self.note_for(conversion("partial_success", docling_timeout(6, 40, summary=False)))
        self.assertEqual(note, "Docling stopped at the 10-minute limit. "
                               "The output covers only the pages it finished.")

    def test_reading_order_timeout_alone_is_not_partial(self):
        # Every page is in the output; only the reading-order step ran late.
        self.assertIsNone(self.note_for(conversion("partial_success", [reading_order_timeout()])))

    def test_all_pages_done_is_not_partial(self):
        self.assertIsNone(self.note_for(conversion("partial_success", docling_timeout(40, 40))))

    def test_partial_success_without_timeout_is_not_partial(self):
        failed_page = SimpleNamespace(category="unknown", error_message="Page 3 failed to process.")
        self.assertIsNone(self.note_for(conversion("partial_success", [failed_page])))

    def test_complete_run_has_no_note(self):
        self.assertIsNone(self.note_for(conversion("success", [])))


class LlamaParseTimeLimitTests(unittest.TestCase):
    def test_polling_timeout_becomes_parser_timeout(self):
        from llama_cloud import PollingTimeoutError

        calls = []

        def parse(**kwargs):
            calls.append(kwargs)
            raise PollingTimeoutError("Polling timed out after 600.0s (timeout: 600s)")

        client = SimpleNamespace(files=SimpleNamespace(create=lambda **kw: SimpleNamespace(id="file-1")),
                                 parsing=SimpleNamespace(parse=parse))
        with mock.patch.dict(os.environ, {"LLAMA_CLOUD_API_KEY": "test-key"}), \
                mock.patch("llama_cloud.LlamaCloud", return_value=client):
            with self.assertRaises(parser_runs.ParserTimeout) as caught:
                parser_runs.parse_with_llamaparse(Path("scan.pdf"))

        self.assertEqual(calls[0]["timeout"], 600)
        self.assertEqual(str(caught.exception),
                         "LlamaParse took longer than 10 minutes, so ParseBench stopped waiting. "
                         "The job may still finish, and be billed, in LlamaCloud.")


class AzureTimeLimitTests(unittest.TestCase):
    def test_azure_timeout_becomes_parser_timeout(self):
        analyze = mock.Mock(side_effect=TimeoutError("not done"))
        with mock.patch("parsers.azure_parser.analyze_layout", analyze):
            with self.assertRaises(parser_runs.ParserTimeout) as caught:
                parser_runs.parse_with_azure(Path("scan.pdf"))

        self.assertEqual(analyze.call_args.kwargs["timeout"], 600)
        self.assertEqual(str(caught.exception),
                         "Azure Document Intelligence took longer than 10 minutes, so ParseBench stopped "
                         "waiting. The job may still finish, and be billed, in Azure.")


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
