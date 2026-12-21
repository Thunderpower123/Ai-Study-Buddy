"""C1: the session namespace and opaque owner filter both constrain vector reads."""
import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException


def test_wrong_owner_token_returns_no_vectors(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    calls = []

    def query(**kwargs):
        calls.append(kwargs)
        # Simulate Pinecone's filter against one existing vector.
        owner = kwargs.get("filter", {}).get("owner", {}).get("$eq")
        matches = [] if owner != "right-token" else [SimpleNamespace(
            score=0.9,
            metadata={"text": "private notes", "owner": "right-token"},
            values=[1.0],
        )]
        return SimpleNamespace(matches=matches)

    monkeypatch.setattr(store.index, "query", query)
    result = asyncio.run(store.search_vectors(
        "session-1", [1.0], owner="wrong-token", score_threshold=0.0,
    ))
    assert result == []
    assert calls[0]["namespace"] == "session-1"
    assert calls[0]["filter"] == {"owner": {"$eq": "wrong-token"}}


def test_query_route_rejects_missing_owner(monkeypatch):
    import pinecone
    from schemas.query import QueryRequest

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    route = importlib.import_module("routes.query")
    monkeypatch.setattr(route, "verify_service_key", lambda request: None)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(route.query(MagicMock(), QueryRequest(question="hello", session_id="s1")))
    assert exc.value.status_code == 400


def test_new_vector_metadata_has_only_opaque_identifiers(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    vector = store._build_vector(
        "random-document-key", "session-1", "personal-notes.pdf",
        "study text", [0.1], 0, owner="a" * 64,
    )
    metadata = vector["metadata"]
    assert metadata["owner"] == "a" * 64
    assert metadata["sourceKey"] == "random-document-key"
    assert "filename" not in metadata
    assert "documentId" not in metadata
    assert "sessionId" not in metadata
