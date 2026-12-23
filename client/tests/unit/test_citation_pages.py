"""F19: citation labels use stored page/slide metadata."""
import importlib
from unittest.mock import MagicMock


def test_page_range_and_slide_label(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    source_section = importlib.import_module("rag.retrieve").source_section
    assert source_section({"pageStart": 12, "pageEnd": 12}) == "Page 12"
    assert source_section({"pageStart": 12, "pageEnd": 14}) == "Pages 12–14"
    assert source_section({"sectionPath": "Slide 4", "pageStart": 4}) == "Slide 4"
    assert source_section({"sectionPath": "1 Motors"}) == "1 Motors"


def test_adjacent_formula_chunks_keep_same_page_and_owner(monkeypatch):
    import asyncio
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    from rag.retrieve import expand_adjacent_formula_chunks
    def fetch(ids, namespace):
        rows = {
            "doc-chunk-12": MagicMock(metadata={"text": "Other formula", "sourceKey": "doc", "owner": "owner", "chunk_index": 12, "pageStart": 2, "sectionPath": "Speed"}),
            "doc-chunk-13": MagicMock(metadata={"text": "Ns = 120 f / P (rpm)", "sourceKey": "doc", "owner": "owner", "chunk_index": 13, "pageStart": 2, "sectionPath": "Speed"}),
            "doc-chunk-14": MagicMock(metadata={"text": "Wrong page", "sourceKey": "doc", "owner": "owner", "chunk_index": 14, "pageStart": 3, "sectionPath": "Speed"}),
        }
        return MagicMock(vectors={key: rows[key] for key in ids if key in rows})
    monkeypatch.setattr(store.index, "fetch", fetch)
    chosen = [{"text": "Speed basics", "sourceKey": "doc", "chunk_index": 11,
               "pageStart": 2, "sectionPath": "Speed", "score": .6, "relevance": .6}]
    expanded = asyncio.run(expand_adjacent_formula_chunks("session", chosen, "owner"))
    assert [row["chunk_index"] for row in expanded] == [11]
    assert "Ns = 120 f / P (rpm)" in expanded[0]["text"]
    assert "Wrong page" not in expanded[0]["text"]


def test_step_angle_question_uses_neighbor_context(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    from rag.retrieve import is_formula_context_question
    assert is_formula_context_question("What is the step angle of the 3-phase VR example?")


def test_plain_question_includes_adjacent_same_section_context(monkeypatch):
    import asyncio
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    retrieve = importlib.import_module("rag.retrieve")
    async def meta(_):
        return None
    async def rewrite(question, _history):
        return question
    async def expand(question):
        return [question]
    async def embed(_):
        return [1.0, 0.0]
    async def search(*args, **kwargs):
        return [{"text": "Relative luminous sensitivity", "sourceKey": "doc",
                 "chunk_index": 7, "sectionPath": "Sensitivity", "pageStart": None,
                 "score": .5, "vector": [1.0, 0.0]}]
    async def nearby(_session, selected, _owner, already=None):
        selected[0]["text"] += " Maximum sensitivity at 5500 Å (555 nm)"
        return selected
    monkeypatch.setattr(retrieve, "detect_meta_command", meta)
    monkeypatch.setattr(retrieve, "detect_detail_mode", lambda _: False)
    monkeypatch.setattr(retrieve, "rewrite_query", rewrite)
    monkeypatch.setattr(retrieve, "expand_query", expand)
    monkeypatch.setattr(retrieve, "get_embedding", embed)
    monkeypatch.setattr(retrieve, "search_vectors", search)
    monkeypatch.setattr(retrieve, "mmr_select", lambda _q, rows, top_k: [dict(rows[0], relevance=.5)])
    monkeypatch.setattr(retrieve, "expand_adjacent_formula_chunks", nearby)
    context, _, _, _ = asyncio.run(retrieve.retrieve_chunks(
        "At what wavelength is the human eye most sensitive?", "s1", [], owner="owner"))
    assert "Maximum sensitivity at 5500 Å (555 nm)" in context
