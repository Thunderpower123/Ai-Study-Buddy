"""Bounded vision transcription for PDF pages lacking a usable text layer."""
import base64
import re

import fitz

from config.settings import settings
from llm.openai_client import background_client as client
from utils.logging import get_logger

logger = get_logger(__name__)

# GPT-6 Luna standard token rates in USD per million. Reserve before each call;
# report measured usage and estimated charge in the ingestion log.
INPUT_RATE = 0.10
OUTPUT_RATE = 0.50
PAGE_RESERVE_USD = 0.005
PAGE_MARKER = re.compile(r"(?m)^--- Page (\d+) ---\n")


def page_blocks(text: str) -> dict[int, str]:
    matches = list(PAGE_MARKER.finditer(text))
    return {int(m.group(1)): text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip()
            for i, m in enumerate(matches)}


async def transcribe_page(page, hint: str) -> tuple[str, int, int]:
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    image_url = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
    response = await client.chat.completions.create(
        model="gpt-6-luna", reasoning_effort="none", max_completion_tokens=3000,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": (
                "Transcribe this study-note page in reading order. Preserve Greek letters, "
                "mathematical symbols, equations, units, tables, and line breaks. "
                "Do not solve or rewrite equations. Return only the transcription. "
                "The OCR hint may contain errors; verify symbols against the image.\n\n"
                f"OCR hint:\n{hint[:8000]}"
            )},
            {"type": "image_url", "image_url": {"url": image_url, "detail": "high"}},
        ]}],
    )
    content = response.choices[0].message.content or ""
    usage = response.usage
    return content.strip(), int(usage.prompt_tokens or 0), int(usage.completion_tokens or 0)


async def enhance_scanned_pdf(file_bytes: bytes, ocr_text: str,
                              budget_usd: float | None = None) -> tuple[str, dict]:
    """Use vision on scanned pages; keep OCR when budget or vision fails."""
    budget = settings.VISION_BUDGET_USD if budget_usd is None else budget_usd
    blocks = page_blocks(ocr_text)
    stats = {"pages_scanned": 0, "pages_vision": 0, "pages_skipped_budget": 0,
             "pages_failed_vision": 0, "input_tokens": 0, "output_tokens": 0,
             "estimated_cost_usd": 0.0, "budget_usd": budget}
    with fitz.open(stream=file_bytes, filetype="pdf") as pdf:
        for number, page in enumerate(pdf, start=1):
            if len(page.get_text(sort=True).strip()) >= 30:
                continue
            stats["pages_scanned"] += 1
            if stats["estimated_cost_usd"] + PAGE_RESERVE_USD > budget:
                stats["pages_skipped_budget"] += 1
                continue
            try:
                result, input_tokens, output_tokens = await transcribe_page(page, blocks.get(number, ""))
                stats["input_tokens"] += input_tokens
                stats["output_tokens"] += output_tokens
                stats["estimated_cost_usd"] = round(
                    (stats["input_tokens"] * INPUT_RATE + stats["output_tokens"] * OUTPUT_RATE)
                    / 1_000_000, 6)
                if result:
                    blocks[number] = result
                    stats["pages_vision"] += 1
                else:
                    stats["pages_failed_vision"] += 1
            except Exception as exc:
                stats["pages_failed_vision"] += 1
                logger.warning("Vision transcription failed on page %s: %s", number, type(exc).__name__)
    text = "\n\n".join(f"--- Page {n} ---\n{body}" for n, body in sorted(blocks.items()) if body)
    logger.info("Vision extraction log: %s", stats)
    return text, stats


async def enhance_scanned_image(file_bytes: bytes, mimetype: str, ocr_text: str,
                                budget_usd: float | None = None) -> tuple[str, dict]:
    """Run the same one-page, budgeted path for an opt-in PNG or JPEG upload."""
    if mimetype not in ("image/png", "image/jpeg"):
        raise ValueError("Cloud vision supports PNG and JPEG images")
    filetype = "png" if mimetype == "image/png" else "jpeg"
    with fitz.open(stream=file_bytes, filetype=filetype) as image:
        pdf_bytes = image.convert_to_pdf()
    return await enhance_scanned_pdf(pdf_bytes, ocr_text, budget_usd)
