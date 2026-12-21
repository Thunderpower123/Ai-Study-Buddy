"""C4 rejects a too-long PDF before extraction, embedding, or vector writes."""
import importlib
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def ingest(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    return importlib.import_module("rag.ingest")


def test_pdf_page_limit(ingest, monkeypatch):
    document = MagicMock()
    document.__enter__.return_value.page_count = 601
    monkeypatch.setattr(ingest.fitz, "open", lambda **kwargs: document)
    with pytest.raises(ingest.PageLimitError, match="600"):
        ingest.check_page_limit(b"%PDF-", "application/pdf")


def test_600_pages_allowed(ingest, monkeypatch):
    document = MagicMock()
    document.__enter__.return_value.page_count = 600
    monkeypatch.setattr(ingest.fitz, "open", lambda **kwargs: document)
    assert ingest.check_page_limit(b"%PDF-", "application/pdf") == 600
