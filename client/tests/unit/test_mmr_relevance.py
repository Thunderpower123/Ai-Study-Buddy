"""F24: MMR relevance and confidence use cosine to ONE query vector, not stored Pinecone scores."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest

QUERY = [1.0, 0.0]


def _mmr():
    return importlib.import_module("rag.mmr")


def test_mmr_ignores_stored_score_and_uses_cosine_to_query():
    # X: high stored score (found by some other variant) but orthogonal to the question.
    # Y: low stored score but close to the question. Cosine must win.
    x = {"text": "X", "score": 0.95, "vector": [0.0, 1.0]}
    y = {"text": "Y", "score": 0.30, "vector": [0.9, 0.4359]}
    picked = _mmr().mmr_select(QUERY, [x, y], top_k=1)
    assert [c["text"] for c in picked] == ["Y"]  # before F24: X


def test_mmr_returns_relevance_and_does_not_mutate_inputs():
    y = {"text": "Y", "score": 0.30, "vector": [0.9, 0.4359]}
    picked = _mmr().mmr_select(QUERY, [y], top_k=1)
    assert picked[0]["relevance"] == pytest.approx(0.9, abs=1e-3)
    assert "relevance" not in y


def test_mmr_works_without_a_stored_score():
    y = {"text": "Y", "vector": [0.9, 0.4359]}
    assert [c["text"] for c in _mmr().mmr_select(QUERY, [y], top_k=1)] == ["Y"]


def test_mmr_keeps_second_strong_question_match_despite_redundancy():
    # A formula-bearing passage can be similar to another relevant passage.
    # The q53 eval candidate was second by question cosine but diversity dropped it.
    candidates = [
        {"text": "overview", "vector": [0.99, 0.14]},
        {"text": "formula", "vector": [0.98, 0.20]},
        {"text": "different topic", "vector": [0.50, -0.87]},
    ]
    picked = _mmr().mmr_select(QUERY, candidates, top_k=2)
    assert [c["text"] for c in picked] == ["overview", "formula"]


@pytest.fixture
def rt(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("rag.retrieve")


def _run(rt, monkeypatch, candidate):
    async def meta(_):
        return None

    async def rewrite(q, h):
        return q

    async def expand(q):
        return [q]

    async def embed(_):
        return QUERY

    async def search(*a, **k):
        return [candidate]

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    monkeypatch.setattr(rt, "detect_detail_mode", lambda q: False)
    monkeypatch.setattr(rt, "rewrite_query", rewrite)
    monkeypatch.setattr(rt, "expand_query", expand)
    monkeypatch.setattr(rt, "get_embedding", embed)
    monkeypatch.setattr(rt, "search_vectors", search)
    return asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))


def test_confidence_medium_from_cosine_even_when_stored_score_is_low(rt, monkeypatch):
    cand = {"text": "T", "score": 0.30, "vector": [0.9, 0.4359], "filename": "f", "chunk_index": 0}
    _, _, confidence, _ = _run(rt, monkeypatch, cand)
    assert confidence == "medium"  # high has no calibrated cutoff


def test_confidence_low_from_cosine_even_when_stored_score_is_high(rt, monkeypatch):
    cand = {"text": "T", "score": 0.95, "vector": [0.1, 0.995], "filename": "f", "chunk_index": 0}
    _, _, confidence, _ = _run(rt, monkeypatch, cand)
    assert confidence == "low"  # before F24: high (mean stored score 0.95)
