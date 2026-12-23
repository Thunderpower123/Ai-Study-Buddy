"""Typed, page-aware representation of extracted document content."""
import re

from extractor.docx_extractor import extract_docx
from extractor.image_extractor import extract_image
from extractor.pdf_extractor import extract_pdf
from extractor.pptx_extractor import extract_pptx
from extractor.text_extractor import extract_text

_PAGE = re.compile(r"^--- (?:Page|Slide) (\d+) ---$")
_FIGURE = re.compile(r"^(?:Figure|Fig\.?|Diagram|Image)\s*\d*\s*[:.\-]", re.I)
_FORMULA = re.compile(r"(?:\b\w+(?:[₀-₉\w]*)\s*=|[∑∫√≈≤≥]|\bsin[α-ωδθ]?\b)")


def _kind(line: str) -> str:
    if line.startswith("| "):
        return "table"
    if _FIGURE.match(line):
        return "figure_caption"
    if _FORMULA.search(line) and len(line) < 250:
        return "formula"
    # "200 Wh/kg" and "300°C" are values, not headings: a plain number needs a real title word,
    # and an all-caps heading needs at least three capital letters.
    if len(line) < 110 and ((line.isupper() and len(re.findall(r"[A-Z]", line)) >= 3)
                            or re.match(r"^(?:\d+(?:\.\d+)+\s+[A-Z]|\d{1,2}\s+(?:[A-Z][a-z]{2,}|[A-Z]{3,}))", line)):
        return "heading"
    return "paragraph"


def elements_from_text(text: str) -> list[dict]:
    """Parse preserved page markers and Markdown tables into typed elements."""
    elements: list[dict] = []
    page: int | None = None
    pending: list[str] = []
    pending_type: str | None = None

    def flush():
        nonlocal pending, pending_type
        if pending:
            elements.append({"type": pending_type, "page": page,
                             "text": "\n".join(pending).strip()})
        pending = []
        pending_type = None

    for raw in text.splitlines():
        line = raw.strip()
        marker = _PAGE.match(line)
        if marker:
            flush()
            page = int(marker.group(1))
            continue
        if not line:
            flush()
            continue
        kind = _kind(line)
        if kind == "table" and pending_type == "table":
            pending.append(line)
        elif kind == "paragraph" and pending_type == "paragraph":
            pending.append(line)
        else:
            flush()
            pending_type = kind
            pending = [line]
    flush()
    return elements


def extract_document_elements(file_bytes: bytes, mimetype: str) -> list[dict]:
    """Return typed elements for every supported upload format."""
    extractors = {
        "application/pdf": extract_pdf,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": extract_docx,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": extract_pptx,
        "text/plain": extract_text,
        "text/markdown": extract_text,
    }
    if mimetype in ("image/png", "image/jpeg"):
        text = extract_image(file_bytes, mimetype)
    elif mimetype in extractors:
        text = extractors[mimetype](file_bytes)
    else:
        raise ValueError(f"Unsupported mimetype: {mimetype}")
    return elements_from_text(text)
