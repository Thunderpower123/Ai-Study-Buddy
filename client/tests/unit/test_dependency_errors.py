"""F3: a failed dependency is an error, not "no matches"."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def mods(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    vs = importlib.import_module("rag.vector_store")
    rt = importlib.import_module("rag.retrieve")
    err = importlib.import_module("utils.errors")
    return vs, rt, err


def _stub_pipeline(rt, monkeypatch, search):
    async def meta(_):
        return None

    async def rewrite(q, h):
        return q

    async def expand(q):
        return [q]

    async def embed(_):
        return [0.1, 0.2]

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    monkeypatch.setattr(rt, "detect_detail_mode", lambda q: False)
    monkeypatch.setattr(rt, "rewrite_query", rewrite)
    monkeypatch.setattr(rt, "expand_query", expand)
    monkeypatch.setattr(rt, "get_embedding", embed)
    monkeypatch.setattr(rt, "search_vectors", search)


def test_search_vectors_raises_on_pinecone_failure(mods, monkeypatch):
    vs, _, err = mods
    fake_index = MagicMock()
    fake_index.query.side_effect = Exception("401 Unauthorized: bad api key")
    monkeypatch.setattr(vs, "index", fake_index)
    with pytest.raises(err.DependencyError) as exc:
        asyncio.run(vs.search_vectors("s1", [0.1, 0.2]))
    assert "bad api key" not in str(exc.value)  # cause stays in the log, not the message


def test_retrieve_chunks_propagates_dependency_error(mods, monkeypatch):
    _, rt, err = mods

    async def failing_search(*a, **k):
        raise err.DependencyError("vector search failed")

    _stub_pipeline(rt, monkeypatch, failing_search)
    with pytest.raises(err.DependencyError):
        asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))


def test_retrieve_chunks_wraps_unexpected_errors(mods, monkeypatch):
    _, rt, err = mods

    async def failing_search(*a, **k):
        raise RuntimeError("something odd")

    _stub_pipeline(rt, monkeypatch, failing_search)
    with pytest.raises(err.DependencyError):
        asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))


def test_genuine_no_matches_still_returns_empty_context(mods, monkeypatch):
    _, rt, _ = mods

    async def no_matches(*a, **k):
        return []

    _stub_pipeline(rt, monkeypatch, no_matches)
    context, sources, confidence, meta = asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))
    assert (context, sources, confidence) == ("", [], "low")
