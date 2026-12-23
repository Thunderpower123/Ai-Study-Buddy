"""C20/F25: typed elements keep section, page, table and formula boundaries."""
from extractor.chunker import chunk_elements


def test_section_and_page_boundaries_with_context_header():
    elements = [
        {"type": "heading", "page": 1, "text": "1 Motors"},
        {"type": "paragraph", "page": 1, "text": "Torque is measured in newton metres."},
        {"type": "paragraph", "page": 2, "text": "Power is measured in watts."},
        {"type": "heading", "page": 2, "text": "1.1 Synchronous speed"},
        {"type": "formula", "page": 2, "text": "Ns = 120f/P"},
    ]
    chunks = chunk_elements(elements, "machines.pdf", max_tokens=400)
    assert len(chunks) == 3
    assert [(c["pageStart"], c["pageEnd"]) for c in chunks] == [(1, 1), (2, 2), (2, 2)]
    assert all("--- Page" not in c["text"] for c in chunks)
    assert chunks[2]["sectionPath"] == "1 Motors › 1.1 Synchronous speed"
    assert chunks[2]["chunkType"] == "formula"
    assert chunks[2]["text"].startswith("machines.pdf › 1 Motors › 1.1 Synchronous speed")
    assert "Ns = 120f/P" in chunks[2]["text"]


def test_long_table_repeats_header_and_keeps_rows_whole():
    rows = ["| Term | Meaning |", "| --- | --- |"] + [f"| row{i} | detail{i} |" for i in range(16)]
    chunks = chunk_elements([{"type": "table", "page": 3, "text": "\n".join(rows)}],
                            "dbms.pdf", max_tokens=45)
    assert len(chunks) > 1
    assert all(c["chunkType"] == "table" and c["pageStart"] == 3 for c in chunks)
    assert all("| Term | Meaning |" in c["text"] for c in chunks)
    assert all(sum(f"| row{i} |" in c["text"] for c in chunks) == 1 for i in range(16))


def test_pdf_ingest_writes_typed_page_metadata(monkeypatch):
    import asyncio
    import importlib
    from unittest.mock import MagicMock
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    ing = importlib.import_module("rag.ingest")
    monkeypatch.setattr(ing, "validate_document_bytes", lambda *a: None)
    monkeypatch.setattr(ing, "check_page_limit", lambda *a: 2)
    monkeypatch.setattr(ing, "extract_pdf", lambda *a: "--- Page 1 ---\n1 Motors\nTorque is measured in newton metres.\n--- Page 2 ---\nNs = 120f/P")
    async def embed(texts):
        return [[1.0] for _ in texts]
    captured = {}
    async def upsert(**kw):
        captured.update(kw)
        return len(kw["chunks"])
    async def summary(records, filename):
        return [], "Document summary"
    monkeypatch.setattr(ing, "build_summary_tree", summary)
    monkeypatch.setattr(ing, "embed_chunks", embed)
    monkeypatch.setattr(ing, "upsert_vectors", upsert)
    body = MagicMock(sessionId="s", documentId="d", filename="machines.pdf",
                     mimetype="application/pdf", file_b64="YWJj", downloadUrl=None,
                     knownHashes=[], visionConsent=False, owner="owner")
    assert asyncio.run(ing.run_ingest(body)) == 3
    assert "--- Page" not in " ".join(captured["chunks"])
    assert captured["locations"][1]["pageStart"] == 2
    assert captured["locations"][1]["chunkType"] == "formula"



def test_long_paragraph_keeps_adjacent_terms_across_token_splits():
    words = [f"term{i}" for i in range(120)]
    chunks = chunk_elements([{"type": "paragraph", "page": 48,
                              "text": " ".join(words)}], "dbms.pdf", max_tokens=45)
    assert len(chunks) > 1
    joined = [chunk["text"] for chunk in chunks]
    assert all(any(f"{a} {b}" in text for text in joined)
               for a, b in zip(words, words[1:]))
