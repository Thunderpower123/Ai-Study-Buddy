"""F15: the rewritten question is embedded once per turn (Step 3 vector reused for MMR)."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest

# Unit vectors, so cosine == dot. Query is [1, 0].
VECS = {
    "A": [0.8, 0.6],   # cosine to query 0.8
    "B": [0.6, 0.8],   # 0.6
    "C": [0.0, 1.0],   # 0.0
}


@pytest.fixture
def rt(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("rag.retrieve")


def _candidates():
    return [
        {"text": "chunk A", "score": 0.8, "vector": VECS["A"], "filename": "f.pdf", "chunk_index": 0},
        {"text": "chunk B", "score": 0.6, "vector": VECS["B"], "filename": "f.pdf", "chunk_index": 1},
        {"text": "chunk C", "score": 0.0, "vector": VECS["C"], "filename": "f.pdf", "chunk_index": 2},
    ]


def _stub(rt, monkeypatch, queries, calls):
    async def meta(_):
        return None

    async def rewrite(q, h):
        return q

    async def expand(q):
        return queries  # queries[0] is the rewritten question, as in production

    async def embed(text):
        calls.append(text)
        return [1.0, 0.0]

    async def search(*a, **k):
        return _candidates()

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    monkeypatch.setattr(rt, "detect_detail_mode", lambda q: False)
    monkeypatch.setattr(rt, "rewrite_query", rewrite)
    monkeypatch.setattr(rt, "expand_query", expand)
    monkeypatch.setattr(rt, "get_embedding", embed)
    monkeypatch.setattr(rt, "search_vectors", search)


def test_normal_question_embeds_each_variant_exactly_once(rt, monkeypatch):
    queries = ["what is x?", "define x", "explain x"]
    calls = []
    _stub(rt, monkeypatch, queries, calls)
    asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))
    assert calls == queries  # before F15: 4 calls, the rewritten question twice


def test_selected_chunks_unchanged_by_reuse(rt, monkeypatch):
    calls = []
    _stub(rt, monkeypatch, ["what is x?", "define x", "explain x"], calls)
    monkeypatch.setattr(rt, "RELEVANCE_MARGIN", 2.0)  # this test is about MMR order; the cutoff has its own test
    context, sources, _, _ = asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))
    # MMR order for query [1,0], lambda 0.5: A, then B (less redundant than... verified by hand), then C
    assert context == "[1] chunk A\n\n---\n\n[2] chunk B\n\n---\n\n[3] chunk C"
    assert [s["section"] for s in sources] == ["Document", "Document", "Document"]


def test_meta_command_embeds_each_variant_once(rt, monkeypatch):
    calls = []
    _stub(rt, monkeypatch, [], calls)

    async def meta(_):
        return "summarise"

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    asyncio.run(rt.retrieve_chunks("summarise this", "s1", []))
    assert len(calls) == 4  # original + 3 sweep queries; before F15: 5
    assert calls[0] == "summarise this"


