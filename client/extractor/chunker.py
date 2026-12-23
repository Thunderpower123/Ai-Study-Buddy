from typing import List
from utils.logging import get_logger

logger = get_logger(__name__)


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    """
    Splits text into overlapping chunks based on word count.

    Args:
        text: The full extracted text string.
        chunk_size: Maximum number of words per chunk.
        overlap: Number of words to overlap between consecutive chunks.

    Returns:
        List of text chunks (strings).

    Why word-based chunking:
        - Preserves semantic meaning better than character-based splitting
        - Aligns better with tokenization used in embedding models

    Overlap:
        Ensures continuity of context across chunk boundaries.
        Example:
            Chunk 1: words 0–499
            Chunk 2: words 450–949 (50-word overlap)
    """

    try:
        if not text or not text.strip():
            logger.warning("Received empty text for chunking.")
            return []

        # Normalize whitespace and split into words
        words = text.split()

        total_words = len(words)

        if total_words == 0:
            logger.warning("No valid words found after splitting.")
            return []

        # Safety: prevent invalid configs
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than 0")
        if overlap >= chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")

        chunks = []
        start = 0

        while start < total_words:
            end = start + chunk_size

            # Slice words safely
            chunk_words = words[start:end]

            # Join into string
            chunk = " ".join(chunk_words).strip()

            if chunk:
                chunks.append(chunk)

            # Move start forward with overlap
            start += (chunk_size - overlap)

        logger.info(
            f"Chunking complete: {len(chunks)} chunks created "
            f"from {total_words} words (chunk_size={chunk_size}, overlap={overlap})"
        )

        return chunks

    except Exception as e:
        logger.error(f"Error during chunking: {e}")
        return []
# C20: use the embedding model's tokenizer; word counts understate formula/table tokens.
import re
import tiktoken
from rag.scope import chapter_from_path

_ENCODING = tiktoken.get_encoding("cl100k_base")


def chunk_elements(elements: list[dict], filename: str, max_tokens: int = 400) -> list[dict]:
    """Build page- and section-bounded chunks from C19 typed elements."""
    if max_tokens < 32:
        raise ValueError("max_tokens must be at least 32")
    chunks: list[dict] = []
    headings: list[str] = []
    pending: list[str] = []
    pending_page: int | None = None
    pending_kind = "paragraph"
    open_heading: tuple[str, int | None] | None = None  # heading with no content under it yet

    def header() -> str:
        return " › ".join([filename, *headings])

    def emit(body: str, page: int | None, kind: str):
        body = body.strip()
        if not body:
            return
        record = {"text": f"{header()}\n\n{body}", "chunkType": kind,
                  "sectionPath": " › ".join(headings)}
        chapter = chapter_from_path(record["sectionPath"])
        if chapter:
            record["chapterKey"] = chapter
        if page is not None:
            record.update(pageStart=page, pageEnd=page)
        chunks.append(record)

    def flush():
        nonlocal pending, pending_page, pending_kind
        if pending:
            emit("\n\n".join(pending), pending_page, pending_kind)
        pending, pending_page, pending_kind = [], None, "paragraph"

    def add(piece: str, page: int | None, budget: int, kind: str):
        nonlocal pending_page, pending_kind
        candidate = "\n\n".join([*pending, piece])
        if pending and (page != pending_page or len(_ENCODING.encode(candidate)) > budget):
            flush()
        pending.append(piece)
        pending_page = page
        if kind == "formula":
            pending_kind = "formula"

    def budget_now() -> int:
        return max(1, max_tokens - len(_ENCODING.encode(header())) - 4)

    for element in elements:
        kind = element.get("type", "paragraph")
        body = (element.get("text") or "").strip()
        page = element.get("page")
        if not body:
            continue
        if kind == "heading":
            flush()
            match = re.match(r"^(\d+(?:\.\d+)*)\b", body)
            if match and "." in match.group(1) and headings:
                headings = headings[:1] + [body]
            else:
                headings = [body]
            # A replaced heading that never got content would vanish from the index.
            if open_heading and open_heading[0] not in headings:
                add(open_heading[0], open_heading[1], budget_now(), "paragraph")
            open_heading = (body, page)
            continue
        open_heading = None
        if page != pending_page:
            flush()
        budget = budget_now()
        if kind == "table":
            flush()
            lines = body.splitlines()
            table_head = lines[:2] if len(lines) > 1 and re.match(r"^\s*\|?\s*:?-{2,}", lines[1]) else lines[:1]
            rows = lines[len(table_head):]
            current = list(table_head)
            for row in rows:
                proposal = "\n".join([*current, row])
                if len(_ENCODING.encode(proposal)) > budget and len(current) > len(table_head):
                    emit("\n".join(current), page, "table")
                    current = [*table_head]
                current.append(row)
            emit("\n".join(current), page, "table")
        elif kind in ("formula", "figure_caption"):
            # Kept whole, in the same chunk as the text around it when it fits.
            add(body, page, budget, kind)
        else:
            words = body.split()
            pieces = []
            current = []
            for word in words:
                candidate = " ".join([*current, word])
                if current and len(_ENCODING.encode(candidate)) > budget:
                    pieces.append(" ".join(current))
                    # Keep the end of a long paragraph in the next chunk so
                    # evidence spanning a token limit remains searchable.
                    current = current[-max(2, budget // 15):]
                    while current and len(_ENCODING.encode(" ".join([*current, word]))) > budget:
                        current.pop(0)
                current.append(word)
            if current:
                pieces.append(" ".join(current))
            for piece in pieces:
                add(piece, page, budget, "paragraph")
    if open_heading:
        add(open_heading[0], open_heading[1], budget_now(), "paragraph")
    flush()
    return chunks

