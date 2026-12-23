"""C22: file and chapter scope must be enforced in Pinecone filters."""
import asyncio
import importlib
from unittest.mock import MagicMock


def test_owner_file_and_chapter_filters_are_combined(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    captured = {}
    def query(**kw):
        captured.update(kw)
        return MagicMock(matches=[])
    monkeypatch.setattr(store.index, "query", query)
    asyncio.run(store.search_vectors("session", [1.0], owner="owner",
                                     source_keys=["file-a"], chapter_key="4"))
    assert captured["filter"] == {"$and": [
        {"owner": {"$eq": "owner"}},
        {"sourceKey": {"$in": ["file-a"]}},
        {"chapterKey": {"$eq": "4"}},
    ]}


def test_chapter_phrase_is_detected():
    from rag.scope import chapter_from_question
    assert chapter_from_question("Quiz me on chapter 4") == "4"
    assert chapter_from_question("What is SQL?") is None


def test_content_only_excludes_summary_vectors_before_top_k(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    captured = {}
    def query(**kw):
        captured.update(kw)
        return MagicMock(matches=[])
    monkeypatch.setattr(store.index, "query", query)
    asyncio.run(store.search_vectors("session", [1.0], owner="owner", content_only=True))
    assert captured["filter"] == {"$and": [
        {"owner": {"$eq": "owner"}}, {"chunkType": {"$ne": "summary"}},
    ]}
