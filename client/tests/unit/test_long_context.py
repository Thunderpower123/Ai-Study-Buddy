"""C23: a small selected file uses all chunks; a large file uses its summary tree."""
from rag.long_context import choose_scope_rows


def test_small_scope_keeps_every_content_chunk():
    rows = [
        {"text": "Chapter one details", "chunkType": "paragraph", "chunk_index": 0},
        {"text": "Chapter two details", "chunkType": "paragraph", "chunk_index": 1},
        {"text": "Short summary", "chunkType": "summary", "chunk_index": 2},
    ]
    chosen = choose_scope_rows(rows, token_limit=100)
    assert [r["chunk_index"] for r in chosen] == [0, 1]


def test_large_scope_uses_all_section_summaries():
    rows = [
        {"text": "long " * 100, "chunkType": "paragraph", "chunk_index": 0},
        {"text": "Section A", "chunkType": "summary", "summaryLevel": "section", "chunk_index": 1},
        {"text": "Section B", "chunkType": "summary", "summaryLevel": "section", "chunk_index": 2},
        {"text": "Whole document", "chunkType": "summary", "summaryLevel": "document", "chunk_index": 3},
    ]
    chosen = choose_scope_rows(rows, token_limit=30)
    assert [r["chunk_index"] for r in chosen] == [1, 2]


def test_selected_file_meta_uses_full_scope_without_vector_search(monkeypatch):
    import asyncio
    import importlib
    from unittest.mock import MagicMock
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    retrieve = importlib.import_module("rag.retrieve")
    async def meta(question):
        return "summarise"
    async def fetch(*args):
        return [
            {"text": "First chapter", "sourceKey": "doc", "pageStart": 1, "chunkType": "paragraph"},
            {"text": "Second chapter", "sourceKey": "doc", "pageStart": 2, "chunkType": "paragraph"},
        ]
    async def forbidden(*args, **kwargs):
        raise AssertionError("small selected scope must not run vector search")
    monkeypatch.setattr(retrieve, "detect_meta_command", meta)
    monkeypatch.setattr(retrieve, "fetch_scope_rows", fetch)
    monkeypatch.setattr(retrieve, "get_embedding", forbidden)
    context, sources, confidence, kind = asyncio.run(retrieve.retrieve_chunks(
        "Summarise this file", "session", [], owner="owner", source_keys=["doc"]))
    assert "First chapter" in context and "Second chapter" in context
    assert [source["section"] for source in sources] == ["Page 1", "Page 2"]
    assert confidence is None and kind == "summarise"


def test_large_summary_tree_falls_back_to_document_nodes_under_budget():
    rows = [
        {"text": "detail " * 100, "chunkType": "paragraph", "chunk_index": 0},
        {"text": "section " * 100, "chunkType": "summary", "summaryLevel": "section", "chunk_index": 1},
        {"text": "Whole document", "chunkType": "summary", "summaryLevel": "document", "chunk_index": 2},
    ]
    chosen = choose_scope_rows(rows, token_limit=30)
    assert [row["chunk_index"] for row in chosen] == [2]
