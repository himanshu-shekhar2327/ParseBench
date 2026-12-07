"""parsers.azure_parser must analyze each document with exactly one Azure call
(spec anti-goal: no extra paid calls) and keep parse_document's signature."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as ns
from unittest import mock

from azure.ai.documentintelligence.models import DocumentContentFormat

from parsers import azure_parser

ENV = {
    "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT": "https://example.invalid/",
    "AZURE_DOCUMENT_INTELLIGENCE_KEY": "test-key",
}


class AzureParserTests(unittest.TestCase):
    def setUp(self):
        handle, name = tempfile.mkstemp(suffix=".pdf")
        os.write(handle, b"%PDF-1.4 test")
        os.close(handle)
        self.path = Path(name)
        self.addCleanup(self.path.unlink)

        # A result that has tables used to trigger a second, Markdown call.
        self.result = ns(content="# Invoice\n\n<table></table>", tables=[object()], pages=[])
        poller = mock.Mock()
        poller.result.return_value = self.result
        self.client = mock.Mock()
        self.client.begin_analyze_document.return_value = poller

    def test_analyze_layout_calls_azure_once_with_markdown(self):
        with mock.patch.dict(os.environ, ENV), \
                mock.patch.object(azure_parser, "DocumentIntelligenceClient", return_value=self.client):
            result = azure_parser.analyze_layout(self.path)

        self.assertIs(result, self.result)
        self.assertEqual(self.client.begin_analyze_document.call_count, 1)
        args, kwargs = self.client.begin_analyze_document.call_args
        self.assertEqual(args[0], "prebuilt-layout")
        self.assertEqual(kwargs["output_content_format"], DocumentContentFormat.MARKDOWN)

    def test_parse_document_returns_markdown_from_one_call(self):
        with mock.patch.dict(os.environ, ENV), \
                mock.patch.object(azure_parser, "DocumentIntelligenceClient", return_value=self.client):
            content = azure_parser.parse_document(str(self.path))

        self.assertEqual(content, "# Invoice\n\n<table></table>")
        self.assertEqual(self.client.begin_analyze_document.call_count, 1)

    def test_missing_settings_raise(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                azure_parser.analyze_layout(self.path)


if __name__ == "__main__":
    unittest.main()
