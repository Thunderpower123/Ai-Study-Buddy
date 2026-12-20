"""F28: confidence cutoffs come from eval data (eval/calibrate.py --stage 2), not from the original guesses."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest

QUERY = [1.0, 0.0]


@pytest.fixture
def rt(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("rag.retrieve")


def test_cutoffs_are_the_calibrated_values(rt):
    # medium 0.434: best Youden J on the calibration half. high: no cutoff reached 90% good with >= 5
    # questions, so it is not calibrated and keeps the old 0.8 (decision log, Day 6).
    assert (rt.CONFIDENCE_MEDIUM, rt.CONFIDENCE_HIGH) == (0.434, 0.8)


def test_label_boundaries(rt):
    assert rt.confidence_label(0.80) == "high"
    assert rt.confidence_label(0.79) == "medium"
    assert rt.confidence_label(0.434) == "medium"
    assert rt.confidence_label(0.433) == "low"
    assert rt.confidence_label(0.0) == "low"


def test_retrieve_labels_cosine_0_5_as_medium(rt, monkeypatch):
    async def meta(_):
        return None

    async def rewrite(q, h):
        return q

    async def expand(q):
        return [q]

    async def embed(_):
        return QUERY

    async def search(*a, **k):
        return [{"text": "T", "score": 0.9, "vector": [0.5, 0.866], "filename": "f", "chunk_index": 0}]

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    monkeypatch.setattr(rt, "detect_detail_mode", lambda q: False)
    monkeypatch.setattr(rt, "rewrite_query", rewrite)
    monkeypatch.setattr(rt, "expand_query", expand)
    monkeypatch.setattr(rt, "get_embedding", embed)
    monkeypatch.setattr(rt, "search_vectors", search)
    _, _, confidence, _ = asyncio.run(rt.retrieve_chunks("what is x?", "s1", []))
    assert confidence == "medium"  # before: low (cosine 0.5 < the old 0.6 cutoff)
