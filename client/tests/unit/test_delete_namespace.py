"""F9: deleting a session's vectors must fail loudly, but a namespace that never existed is not a failure."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def vs(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("rag.vector_store")


class _ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _index_raising(error):
    index = MagicMock()
    index.delete.side_effect = error
    return index


def test_missing_namespace_counts_as_deleted(vs, monkeypatch):
    # A session with no documents has no namespace; deleting it must still succeed.
    monkeypatch.setattr(vs, "index", _index_raising(_ApiError(404, "Namespace not found")))
    asyncio.run(vs.delete_namespace("empty-session"))  # must not raise


def test_other_pinecone_errors_still_raise(vs, monkeypatch):
    monkeypatch.setattr(vs, "index", _index_raising(_ApiError(500, "internal error")))
    with pytest.raises(_ApiError):
        asyncio.run(vs.delete_namespace("s1"))


@pytest.fixture
def route(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    mod = importlib.import_module("routes.delete_namespace")
    monkeypatch.setattr(mod, "verify_service_key", lambda request: None)
    return mod


def test_route_returns_http_error_when_delete_fails(route, monkeypatch):
    async def boom(_):
        raise RuntimeError("pinecone down: secret-detail")

    monkeypatch.setattr(route, "delete_namespace", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(route.delete_namespace_route(MagicMock(), MagicMock(sessionId="s1")))
    assert exc.value.status_code >= 500
    assert "secret-detail" not in str(exc.value.detail)


def test_route_succeeds_when_delete_works(route, monkeypatch):
    async def ok(_):
        return None

    cleared = []

    async def clear(session_id):
        cleared.append(session_id)

    monkeypatch.setattr(route, "delete_namespace", ok)
    monkeypatch.setattr(route, "delete_chat_history", clear)
    result = asyncio.run(route.delete_namespace_route(MagicMock(), MagicMock(sessionId="s1")))
    assert result.success is True
    assert cleared == ["s1"]
