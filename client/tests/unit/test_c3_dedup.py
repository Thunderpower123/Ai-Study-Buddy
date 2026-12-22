"""C3: a duplicate upload is rejected before any extraction or embedding."""
import asyncio
import base64
import hashlib
import importlib
from unittest.mock import MagicMock

import pytest


def test_known_hash_stops_before_extraction(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    ingest = importlib.import_module("rag.ingest")
    request = importlib.import_module("schemas.ingest").IngestRequest
    error = importlib.import_module("utils.errors").EmptyDocumentError
    data = b"%PDF-duplicate"

    def forbidden(*args, **kwargs):
        raise AssertionError("extraction must not run")

    monkeypatch.setattr(ingest, "check_page_limit", forbidden)
    monkeypatch.setattr(ingest, "extract_pdf", forbidden)
    body = request(file_b64=base64.b64encode(data).decode(), filename="a.pdf",
                   mimetype="application/pdf", sessionId="s", documentId="d",
                   knownHashes=[hashlib.sha256(data).hexdigest()])
    with pytest.raises(error, match="already"):
        asyncio.run(ingest.run_ingest(body))
