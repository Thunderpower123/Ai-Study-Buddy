import asyncio
from types import SimpleNamespace

import fitz
import base64
import importlib
from unittest.mock import MagicMock


def test_vision_budget_processes_all_needed_pages_until_spend_cap(monkeypatch):
    from extractor import vision_fallback

    async def fake_create(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="P = α + β"))],
            usage=SimpleNamespace(prompt_tokens=2000, completion_tokens=1000),
        )

    monkeypatch.setattr(vision_fallback.client.chat.completions, "create", fake_create)
    pdf = fitz.open()
    for _ in range(3):
        pdf.new_page()
    text, stats = asyncio.run(vision_fallback.enhance_scanned_pdf(
        pdf.tobytes(), "--- Page 1 ---\nOCR\n\n--- Page 2 ---\nOCR\n\n--- Page 3 ---\nOCR",
        budget_usd=0.02,
    ))
    assert text.count("P = α + β") == 3
    assert stats["pages_vision"] == 3
    assert stats["pages_skipped_budget"] == 0
    assert stats["input_tokens"] == 6000
    assert stats["output_tokens"] == 3000
    assert 0 < stats["estimated_cost_usd"] <= 0.02


def test_vision_budget_skips_when_cap_cannot_cover_next_page(monkeypatch):
    from extractor import vision_fallback

    async def forbidden(**kwargs):
        raise AssertionError("API should not be called")

    monkeypatch.setattr(vision_fallback.client.chat.completions, "create", forbidden)
    pdf = fitz.open()
    pdf.new_page()
    text, stats = asyncio.run(vision_fallback.enhance_scanned_pdf(
        pdf.tobytes(), "--- Page 1 ---\nOCR", budget_usd=0.001,
    ))
    assert "OCR" in text
    assert stats["pages_vision"] == 0
    assert stats["pages_skipped_budget"] == 1


def test_ingest_never_calls_vision_without_consent(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    ingest = importlib.import_module("rag.ingest")
    request = importlib.import_module("schemas.ingest").IngestRequest
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "Readable document text")
    payload = base64.b64encode(pdf.tobytes()).decode()
    called = []

    async def vision(*args):
        called.append(True)
        return "--- Page 1 ---\nVision text", {}

    async def embed(chunks):
        return [[0.1] for _ in chunks]

    async def upsert(**kwargs):
        return len(kwargs["chunks"])

    monkeypatch.setattr(ingest, "extract_pdf", lambda _: "--- Page 1 ---\nReadable document text")
    monkeypatch.setattr(ingest, "enhance_scanned_pdf", vision)
    async def summary(records, filename):
        return [], "Document summary"
    monkeypatch.setattr(ingest, "build_summary_tree", summary)
    monkeypatch.setattr(ingest, "embed_chunks", embed)
    monkeypatch.setattr(ingest, "upsert_vectors", upsert)
    fields = dict(file_b64=payload, filename="a.pdf", mimetype="application/pdf",
                  sessionId="s", documentId="d")
    asyncio.run(ingest.run_ingest(request(**fields)))
    assert called == []
    asyncio.run(ingest.run_ingest(request(**fields, visionConsent=True)))
    assert called == [True]


def test_image_vision_keeps_page_number_and_budget(monkeypatch):
    from extractor import vision_fallback

    async def fake_create(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ω = 2πf"))],
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100),
        )

    monkeypatch.setattr(vision_fallback.client.chat.completions, "create", fake_create)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 100), False)
    text, stats = asyncio.run(vision_fallback.enhance_scanned_image(
        pix.tobytes("png"), "image/png", "--- Page 1 ---\nOCR", budget_usd=0.01,
    ))
    assert "--- Page 1 ---\nω = 2πf" in text
    assert stats["pages_vision"] == 1

