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


def test_ingest_stores_every_vector_on_the_right_text(modules, monkeypatch):
    _, ing = modules
    captured = {}

    async def fake_upsert(**kw):
        captured.update(kw)
        return len(kw["chunks"])

    monkeypatch.setattr(ing, "extract_text", lambda b: "ignored")
    monkeypatch.setattr(ing, "chunk_text", lambda t: list(CHUNKS))
    monkeypatch.setattr(ing, "upsert_vectors", fake_upsert)

    body = MagicMock(
        sessionId="s", documentId="d", filename="f.txt",
        mimetype="text/plain", file_b64="aWdub3JlZA==", downloadUrl=None,
    )
    stored = asyncio.run(ing.run_ingest(body))

    assert stored == 2
    assert captured["chunks"] == ["alpha text", "gamma text"]
    assert captured["vectors"] == [_vec("alpha text"), _vec("gamma text")]
