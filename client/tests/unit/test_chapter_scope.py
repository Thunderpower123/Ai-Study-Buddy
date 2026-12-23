"""A chapter selected without a file is still read in full for broad tasks."""
import asyncio
import importlib
from unittest.mock import MagicMock


def _store(monkeypatch, metadata):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    index = MagicMock()
    index.list.return_value = [list(metadata)]
    index.fetch.return_value = MagicMock(
        vectors={key: MagicMock(metadata=value) for key, value in metadata.items()})
    monkeypatch.setattr(store, "index", index)
    return index


def _row(source, chapter, owner="me", n=0):
    return {"text": f"{source} chapter {chapter} {owner}", "sourceKey": source, "owner": owner,
            "chapterKey": chapter, "chunk_index": n, "sectionPath": f"{chapter}.1 T"}


METADATA = {"a-chunk-0": _row("a", "4"), "a-chunk-1": _row("a", "5", n=1),
            "b-chunk-0": _row("b", "4"), "c-chunk-0": _row("c", "4", owner="someone")}


def test_chapter_only_reads_every_owned_file_in_the_session(monkeypatch):
    index = _store(monkeypatch, METADATA)
    long_context = importlib.import_module("rag.long_context")
    rows = asyncio.run(long_context.fetch_scope_rows("s1", None, "me", "4"))
    assert [r["vector_id"] for r in rows] == ["a-chunk-0", "b-chunk-0"]
    assert index.list.call_args.kwargs == {"namespace": "s1"}


def test_chapter_request_without_files_takes_the_whole_scope_route(monkeypatch):
    _store(monkeypatch, METADATA)
    rt = importlib.import_module("rag.retrieve")

    async def meta(_):
        return "quiz"

    monkeypatch.setattr(rt, "detect_meta_command", meta)
    context, sources, _, _ = asyncio.run(rt.retrieve_chunks("quiz me on chapter 4", "s1", [], owner="me"))
    assert "a chapter 4" in context and "b chapter 4" in context
    assert "chapter 5" not in context and "someone" not in context
    assert [s["citation"] for s in sources] == [1, 2]
