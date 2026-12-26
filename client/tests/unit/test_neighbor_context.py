"""Neighbor context is bounded, never duplicated or taken from summaries; acronyms anchor."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def env(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    rt = importlib.import_module("rag.retrieve")
    store = importlib.import_module("rag.vector_store")

    async def meta(_):
        return None

    async def rewrite(question, _history):
        return question

    async def expand(question):
        return [question]

    async def embed(_):
        return [1.0, 0.0]

    for name, value in [("detect_meta_command", meta), ("detect_detail_mode", lambda _: False),
                        ("rewrite_query", rewrite), ("expand_query", expand), ("get_embedding", embed),
                        ("mmr_select", lambda q, c, top_k: [{**r, "relevance": 0.5} for r in c[:top_k]])]:
        monkeypatch.setattr(rt, name, value)
    return rt, store, monkeypatch


def row(n, text):
    return {"text": text, "score": 0.5, "vector": [1.0, 0.0], "chunk_index": n,
            "sourceKey": "doc", "pageStart": 1, "pageEnd": 1, "sectionPath": "S"}


def run(env, question, rows, neighbors=(), broad=()):
    rt, store, monkeypatch = env

    async def search(*_a, **kw):
        return [dict(r) for r in (rows if kw["score_threshold"] > 0 else broad)]

    def fetch(ids, namespace):
        found = {f"doc-chunk-{m['chunk_index']}": MagicMock(metadata=m) for m in neighbors}
        return MagicMock(vectors={i: found[i] for i in ids if i in found})

    monkeypatch.setattr(rt, "search_vectors", search)
    monkeypatch.setattr(store, "index", MagicMock(fetch=fetch))
    return asyncio.run(rt.retrieve_chunks(question, "s", []))[0]


def test_selected_neighbor_is_not_attached_twice(env):
    rows = [row(10, "alpha"), row(20, "beta"), row(11, "gamma evidence")]
    context = run(env, "Tell me about alpha", rows, neighbors=[row(11, "h\n\ngamma evidence")])
    assert context.count("gamma evidence") == 1


def test_summary_vector_is_not_attached_as_source_text(env):
    summary = {**row(11, "h\n\ngenerated summary"), "chunkType": "summary"}
    context = run(env, "Tell me about alpha", [row(10, "alpha")], neighbors=[summary])
    assert "generated summary" not in context


def test_neighbor_context_is_bounded(env):
    near = [row(n, "h\n\n" + f"n{n} " * 800) for n in (8, 9, 11, 12)]
    context = run(env, "Give the formula for alpha", [row(10, "alpha")], neighbors=near)
    assert "alpha" in context and len(context) < 6000


def test_acronym_recovers_the_chunk_that_contains_it(env):
    hit = row(40, "The stator core is made of CRGO steel")
    context = run(env, "What does CRGO stand for and where is it used here?",
                  [row(1, "unrelated")], broad=[row(1, "unrelated"), hit])
    assert "CRGO steel" in context


def test_acronym_adds_nothing_when_already_covered(env):
    context = run(env, "What does CRGO mean?", [row(1, "CRGO is a steel")],
                  broad=[row(40, "CRGO appears again")])
    assert "appears again" not in context


def test_weak_passages_are_dropped_but_multipart_keeps_two(env):
    rt, _, monkeypatch = env
    scores = [0.60, 0.45, 0.44, 0.55]
    monkeypatch.setattr(rt, "mmr_select", lambda q, c, top_k: [
        {**r, "relevance": s} for r, s in zip(c, scores)])
    rows = [row(10, "first"), row(20, "second"), row(30, "weak"), row(40, "close")]
    context = run(env, "Explain alpha and beta", rows)
    assert "first" in context and "second" in context and "close" in context
    assert "weak" not in context
