"""F1: an empty embedding must not shift later vectors onto the wrong text."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest

CHUNKS = ["alpha text", "   ", "gamma text"]  # empty chunk in the middle


def _vec(text: str):
    """Deterministic fake embedding: identifies its source text by first letter."""
    return [float(ord(text.strip()[0]))] if text.strip() else []


async def _fake_batch(texts):
    return [_vec(t) for t in texts]


@pytest.fixture
def modules(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    emb = importlib.import_module("rag.embeddings")
    ing = importlib.import_module("rag.ingest")
    monkeypatch.setattr(emb, "get_embeddings_batch", _fake_batch)
    return emb, ing


def test_embed_chunks_is_positionally_aligned(modules):
    emb, _ = modules
    out = asyncio.run(emb.embed_chunks(CHUNKS))
    assert len(out) == len(CHUNKS)
    assert out[0] == _vec("alpha text")
    assert out[1] is None
    assert out[2] == _vec("gamma text")


def test_embed_chunks_deduplicates_and_runs_batches_with_a_cap(modules, monkeypatch):
    emb, _ = modules
    emb.clear_embedding_cache()
    active = 0
    peak = 0
    calls = []

    async def batch(texts):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        calls.append(list(texts))
        await asyncio.sleep(0.01)
        active -= 1
        return [_vec(t) for t in texts]

    monkeypatch.setattr(emb, "get_embeddings_batch", batch)
    monkeypatch.setattr(emb, "BATCH_SIZE", 2)
    chunks = ["alpha", "beta", "gamma", "delta", "epsilon", "alpha", "beta"]
    first = asyncio.run(emb.embed_chunks(chunks))
    assert first == [_vec(t) for t in chunks]
    assert sum(map(len, calls)) == 5
    assert 1 < peak <= 3
    calls.clear()
    assert asyncio.run(emb.embed_chunks(chunks)) == first
    assert calls == []
    emb.clear_embedding_cache()


def test_ingest_stores_every_vector_on_the_right_text(modules, monkeypatch):
    _, ing = modules
    captured = {}

    async def fake_upsert(**kw):
        captured.update(kw)
        return len(kw["chunks"])

    monkeypatch.setattr(ing, "extract_text", lambda b: "ignored")
    monkeypatch.setattr(ing, "chunk_elements", lambda elements, filename: [{"text": c} for c in CHUNKS])
    async def summary(records, filename):
        return [], "Document summary"
    monkeypatch.setattr(ing, "build_summary_tree", summary)
    monkeypatch.setattr(ing, "upsert_vectors", fake_upsert)

    body = MagicMock(
        sessionId="s", documentId="d", filename="f.txt",
        mimetype="text/plain", file_b64="aWdub3JlZA==", downloadUrl=None,
    )
    stored = asyncio.run(ing.run_ingest(body))

    assert stored == 3
    assert captured["chunks"][:2] == ["alpha text", "gamma text"]
    assert captured["vectors"][:2] == [_vec("alpha text"), _vec("gamma text")]


