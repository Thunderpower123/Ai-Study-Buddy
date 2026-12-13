"""
extractor/symbol_restorer.py
────────────────────────────
Tier 1 polish — restore corrupted engineering symbols in PDF-extracted text.

PyMuPDF (fitz) mangles many Unicode symbols when extracting text from PDFs:
  α (alpha)  → "a" or "α" or garbage
  β (beta)   → "b" or "ß"
  ω (omega)  → "w" or "ω"
  Ω (Omega)  → "O" or "W" or "Ω"
  μ (mu)     → "m" or "µ"
  Δ (delta)  → "D" or "Δ"
  θ (theta)  → "0" or "θ"
  λ (lambda) → "l" or "λ"
  π (pi)     → "p" or "π"
  σ (sigma)  → "o" or "σ"
  ∞ (inf)    → "∞" or "8" (rotated)

Strategy
────────
Send each chunk to Groq Llama 3 with a narrow system prompt:
  "You are a symbol correction tool. Fix only corrupted Greek letters and
   mathematical symbols. Do not change any other text. Return the corrected
   text only, with no commentary."

This is a post-extraction, pre-chunking step. The hook is already written in
rag/ingest.py. Uncomment it after the first successful end-to-end upload test
so you can verify real corruption before enabling.

Usage (from rag/ingest.py):
    from extractor.symbol_restorer import restore_symbols
    if mimetype == "application/pdf":
        text = await restore_symbols(text)
"""

from config.settings import settings
from llm.groq_client import client as groq_client
from utils.logging import get_logger

logger = get_logger(__name__)

# Only restore symbols if the text is long enough to be worth a Groq call.
# Below this threshold we skip — single-page or near-empty extractions
# rarely have meaningful symbol corruption worth fixing.
MIN_LENGTH_TO_RESTORE = 200  # characters


async def restore_symbols(text: str) -> str:
    """
    Send extracted PDF text to Groq Llama 3 to restore corrupted symbols.

    Returns:
        str: corrected text, or original text if restoration fails / is skipped.
    """
    if not text or len(text) < MIN_LENGTH_TO_RESTORE:
        logger.info(f"Symbol restoration skipped — text too short ({len(text)} chars)")
        return text

    try:
        response = await groq_client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a symbol correction tool for academic documents. "
                        "Some Greek letters and mathematical symbols were corrupted during PDF text extraction. "
                        "Your only job is to identify and fix corrupted symbols (α β γ δ ε ζ η θ ι κ λ μ ν ξ π ρ σ τ υ φ χ ψ ω "
                        "Α Β Γ Δ Ε Ζ Η Θ Ι Κ Λ Μ Ν Ξ Π Ρ Σ Τ Υ Φ Χ Ψ Ω ∞ ∑ ∫ ∂ √ ≈ ≠ ≤ ≥ ∈ ∉ ∩ ∪ ⊂ ⊃). "
                        "Do NOT change any other text, spelling, punctuation, or formatting. "
                        "Return ONLY the corrected text with no commentary, explanation, or markdown."
                    ),
                },
                {
                    "role": "user",
                    "content": text,
                },
            ],
            max_tokens=4096,
            temperature=0.0,  # deterministic — we want exact corrections, not creative rewrites
        )

        restored = response.choices[0].message.content
        if restored and restored.strip():
            logger.info(
                f"Symbol restoration complete — "
                f"original={len(text)} chars, restored={len(restored)} chars"
            )
            return restored
        else:
            logger.warning("Symbol restoration returned empty response — using original text")
            return text

    except Exception as e:
        # Never let symbol restoration break the ingest pipeline.
        # Log the error and return the original text unchanged.
        logger.error(f"Symbol restoration failed: {e} — using original text")
        return text
