"""C21/F32: every section contributes to a two-level summary tree."""
import asyncio
from rag.summaries import build_summary_tree


def test_section_and_document_summaries_cover_all_sections():
    chunks = [
        {"text": "notes.pdf › 1 Motors\n\nTorque basics", "sectionPath": "1 Motors", "pageStart": 1},
        {"text": "notes.pdf › 2 Generators\n\nVoltage basics", "sectionPath": "2 Generators", "pageStart": 5},
    ]
    calls = []
    async def summarize(text, label):
        calls.append((label, text))
        return f"Summary of {label}"
    section_rows, document_summary = asyncio.run(build_summary_tree(chunks, "notes.pdf", summarize))
    assert len(section_rows) == 2
    assert {r["sectionPath"] for r in section_rows} == {"1 Motors", "2 Generators"}
    assert all(r["chunkType"] == "summary" for r in section_rows)
    assert section_rows[0]["pageStart"] == 1
    assert document_summary == "Summary of notes.pdf"
    assert "Summary of 1 Motors" in calls[-1][1]
    assert "Summary of 2 Generators" in calls[-1][1]


def test_ingest_returns_document_summary_and_indexes_summary_nodes(monkeypatch):
    import importlib
    from unittest.mock import MagicMock
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    ing = importlib.import_module("rag.ingest")
    monkeypatch.setattr(ing, "validate_document_bytes", lambda *a: None)
    monkeypatch.setattr(ing, "extract_text", lambda *a: "Some study notes")
    async def summarize(chunks, filename):
        return ([{"text": "notes.txt › Page 1\n\nSection summary", "sectionPath": "Page 1",
                  "chunkType": "summary"}], "Whole document summary")
    monkeypatch.setattr(ing, "build_summary_tree", summarize, raising=False)
    async def embed(texts):
        return [[1.0] for _ in texts]
    captured = {}
    async def upsert(**kwargs):
        captured.update(kwargs)
        return len(kwargs["chunks"])
    monkeypatch.setattr(ing, "embed_chunks", embed)
    monkeypatch.setattr(ing, "upsert_vectors", upsert)
    body = MagicMock(sessionId="s", documentId="d", filename="notes.txt", mimetype="text/plain",
                     file_b64="YWJj", downloadUrl=None, knownHashes=[], visionConsent=False, owner="owner")
    result = asyncio.run(ing.run_ingest(body, include_metadata=True))
    assert result["summary"] == "Whole document summary"
    assert result["chunks_stored"] == 3
    assert [loc["chunkType"] for loc in captured["locations"]] == ["paragraph", "summary", "summary"]


def test_section_summaries_run_with_bounded_concurrency():
    chunks = [{"text": f"n.pdf › Section {n}\n\nText {n}", "sectionPath": f"Section {n}"}
              for n in range(6)]
    async def exercise():
        active = 0
        peak = 0
        async def summarize(text, label):
            nonlocal active, peak
            if label == "n.pdf":
                return "Document summary"
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.02)
            active -= 1
            return f"Summary {label}"
        rows, _ = await build_summary_tree(chunks, "n.pdf", summarize)
        return peak, rows
    peak, rows = asyncio.run(exercise())
    assert 1 < peak <= 4
    assert [row["sectionPath"] for row in rows] == [f"Section {n}" for n in range(6)]


def test_section_summary_keeps_chapter_scope():
    chunks = [{"text": "n.pdf › 2 Motors\n\nTorque", "sectionPath": "2 Motors",
               "chapterKey": "2", "pageStart": 4}]
    async def summarize(text, label):
        return "Summary"
    rows, _ = asyncio.run(build_summary_tree(chunks, "n.pdf", summarize))
    assert rows[0]["chapterKey"] == "2"
