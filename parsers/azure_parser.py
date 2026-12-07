import os
from pathlib import Path

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeResult, DocumentContentFormat
from azure.core.credentials import AzureKeyCredential


def analyze_layout(file_path: str | Path) -> AnalyzeResult:
    """Run Azure's prebuilt-layout model once, with Markdown output.

    The single result carries both the Markdown (``result.content``, tables
    included) and the layout (pages, lines, words, paragraphs, tables and
    figures with their bounding polygons), so no second paid call is needed.
    """
    endpoint = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
    key = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")

    if not endpoint or not key:
        raise RuntimeError(
            "Set AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT and "
            "AZURE_DOCUMENT_INTELLIGENCE_KEY first."
        )

    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(path)

    client = DocumentIntelligenceClient(
        endpoint=endpoint,
        credential=AzureKeyCredential(key),
    )

    with path.open("rb") as document:
        poller = client.begin_analyze_document(
            "prebuilt-layout",
            body=document,
            content_type="application/octet-stream",
            output_content_format=DocumentContentFormat.MARKDOWN,
        )

    return poller.result()


def parse_document(file_path: str | Path) -> str:
    """Extract document content as Markdown using Azure Document Intelligence."""
    return analyze_layout(file_path).content or ""
