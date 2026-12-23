"""F23: a document that yields nothing searchable is rejected with a reason, never stored as ready."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def mods(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    ing = importlib.import_module("rag.ingest")
    route = importlib.import_module("routes.ingest")
    err = importlib.import_module("utils.errors")
    return ing, route, err


def _body():
    return MagicMock(
        sessionId="s", documentId="d", filename="scan.pdf",
        mimetype="text/plain", file_b64="aWdub3JlZA==", downloadUrl=None, owner="0" * 64,
    )


def test_no_extracted_text_raises(mods, monkeypatch):
    ing, _, err = mods
    monkeypatch.setattr(ing, "extract_text", lambda b: "   ")
    with pytest.raises(err.EmptyDocumentError):
        asyncio.run(ing.run_ingest(_body()))


def test_no_chunks_raises(mods, monkeypatch):
    ing, _, err = mods
    monkeypatch.setattr(ing, "extract_text", lambda b: "some text")
    monkeypatch.setattr(ing, "chunk_elements", lambda elements, filename: [])
    with pytest.raises(err.EmptyDocumentError):
        asyncio.run(ing.run_ingest(_body()))


def test_all_embeddings_empty_raises(mods, monkeypatch):
    ing, _, err = mods

    async def all_none(chunks):
        return [None for _ in chunks]

    monkeypatch.setattr(ing, "extract_text", lambda b: "some text")
    monkeypatch.setattr(ing, "chunk_elements", lambda elements, filename: [{"text": "a"}, {"text": "b"}])
    async def summary(records, filename):
        return [], "Document summary"
    monkeypatch.setattr(ing, "build_summary_tree", summary)
    monkeypatch.setattr(ing, "embed_chunks", all_none)
    with pytest.raises(err.EmptyDocumentError):
        asyncio.run(ing.run_ingest(_body()))


def test_route_maps_empty_document_to_422_with_reason(mods, monkeypatch):
    _, route, err = mods

    async def empty(_, **kwargs):
        raise err.EmptyDocumentError("No readable text found in this file.")

    monkeypatch.setattr(route, "verify_service_key", lambda r: None)
    monkeypatch.setattr(route, "run_ingest", empty)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(route.ingest(MagicMock(), _body()))
    assert exc.value.status_code == 422
    assert "No readable text" in exc.value.detail


