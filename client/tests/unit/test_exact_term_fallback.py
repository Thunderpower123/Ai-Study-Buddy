"""A precise term can recover a relevant chunk below the dense threshold."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def rt(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    module = importlib.import_module("rag.retrieve")

    async def meta(_):
        return None

    async def rewrite(question, _history):
        return question

    async def expand(question):
        return [question]

    async def embed(_):
        return [1.0, 0.0]

    monkeypatch.setattr(module, "detect_meta_command", meta)
    monkeypatch.setattr(module, "detect_detail_mode", lambda _: False)
    monkeypatch.setattr(module, "rewrite_query", rewrite)
    monkeypatch.setattr(module, "expand_query", expand)
    monkeypatch.setattr(module, "get_embedding", embed)
    return module


@pytest.mark.parametrize("question,chunk,score", [
    ("What colour and wavelength are listed for the 'stop' traffic signal?",
     "Traffic signal – Stop | Red | ~650 nm", 0.393),
    ("What is the expression for the distribution factor kd?",
     "Distribution factor: kd = sin(mβ/2) / (m sin(β/2))", 0.2215),
])
def test_exact_term_fallback_recovers_evidence(rt, monkeypatch, question, chunk, score):
    async def search(*_args, **kwargs):
        if kwargs["score_threshold"] > score:
            return []
        return [{"text": chunk, "score": score, "vector": [1.0, 0.0],
                 "chunk_index": 1, "sourceKey": "doc"}]

    monkeypatch.setattr(rt, "search_vectors", search)
    context, _, _, _ = asyncio.run(rt.retrieve_chunks(question, "s1", [], owner="owner"))
    assert chunk in context


def test_fallback_rejects_unrelated_low_score_chunk(rt, monkeypatch):
    async def search(*_args, **kwargs):
        if kwargs["score_threshold"] > 0.3:
            return []
        return [{"text": "Unrelated chapter about motors", "score": 0.3,
                 "vector": [1.0, 0.0], "chunk_index": 2}]

    monkeypatch.setattr(rt, "search_vectors", search)
    context, _, _, _ = asyncio.run(rt.retrieve_chunks("What is the distribution factor kd?", "s1", []))
    assert context == ""


def test_exact_anchor_runs_when_unrelated_high_score_result_exists(rt, monkeypatch):
    question = "What is the expression for the distribution factor kd?"
    exact = "Distribution factor: kd = sin(mβ/2) / (m sin(β/2))"
    async def search(*_args, **kwargs):
        if kwargs["score_threshold"] > 0:
            return [{"text": "Unrelated illumination concept", "score": .42,
                     "vector": [1.0, 0.0], "chunk_index": 2, "sourceKey": "other"}]
        return [{"text": exact, "score": .38, "vector": [1.0, 0.0],
                 "chunk_index": 173, "sourceKey": "doc"}]
    monkeypatch.setattr(rt, "search_vectors", search)
    async def no_neighbors(*args):
        return args[1]
    monkeypatch.setattr(rt, "expand_adjacent_formula_chunks", no_neighbors)
    context, _, _, _ = asyncio.run(rt.retrieve_chunks(question, "s1", [], owner="owner"))
    assert exact in context
