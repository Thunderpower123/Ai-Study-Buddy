"""C1 vector locations retain page and slide context across chunk boundaries."""
import importlib
from unittest.mock import MagicMock


def test_page_range_and_section_path(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    locations = store._chunk_locations([
        "--- Page 2 ---\nfirst part",
        "more of page 2\n--- Page 3 ---\nstart of page 3",
        "rest of page 3",
    ])
    assert locations[0] == {
        "chunkType": "text", "sectionPath": "Page 2", "pageStart": 2, "pageEnd": 2,
    }
    assert locations[1]["pageStart"] == 2
    assert locations[1]["pageEnd"] == 3
    assert locations[2]["sectionPath"] == "Page 3"


def test_unpaged_document_keeps_type_without_inventing_pages(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    store = importlib.import_module("rag.vector_store")
    assert store._chunk_locations(["DOCX text"])[0] == {
        "chunkType": "text", "sectionPath": "",
    }
