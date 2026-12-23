import base64
import hashlib
from io import BytesIO

import fitz
from pptx import Presentation

from extractor.pdf_extractor import extract_pdf
from extractor.pptx_extractor import extract_pptx
from extractor.docx_extractor import extract_docx
from extractor.text_extractor import extract_text
from extractor.image_extractor import extract_image
from extractor.vision_fallback import enhance_scanned_pdf, enhance_scanned_image
from extractor.chunker import chunk_elements
from extractor.layout_elements import elements_from_text
from rag.summaries import build_summary_tree

from rag.embeddings import embed_chunks
from rag.vector_store import upsert_vectors

from schemas.ingest import IngestRequest
from utils.logging import get_logger
from utils.errors import EmptyDocumentError, EMPTY_DOCUMENT_REASON, PageLimitError
from utils.file_validation import validate_document_bytes
from utils.object_download import download_original

logger = get_logger(__name__)

MAX_PAGES = 600


def check_page_limit(file_bytes: bytes, mimetype: str) -> int | None:
    """Reject oversized PDFs/presentations before extraction or paid embedding calls."""
    try:
        if mimetype == "application/pdf":
            with fitz.open(stream=file_bytes, filetype="pdf") as document:
                count = document.page_count
        elif mimetype == "application/vnd.openxmlformats-officedocument.presentationml.presentation":
            count = len(Presentation(BytesIO(file_bytes)).slides)
        else:
            return None  # DOCX has no stable page count without rendering.
    except Exception as exc:
        raise EmptyDocumentError("File could not be opened as a document.") from exc
    if count > MAX_PAGES:
        raise PageLimitError(f"File exceeds the {MAX_PAGES}-page limit")
    return count


async def run_ingest(body: IngestRequest, include_metadata: bool = False) -> int | dict:
    """
    Full ingestion pipeline:

    1. Download from object storage (or decode legacy base64 in tests) → bytes
    2. Extract text (PDF / PPTX / DOCX / plain text)
    3. Preserve symbols from the text layer or OCR; validate formulas in the eval corpus
    4. Chunk text
    5. Generate embeddings
    6. Upsert vectors to Pinecone with an opaque owner and source key

    Returns:
        int: number of chunks stored
    """

    try:
        logger.info(
            f"Starting ingest | session={body.sessionId} | document={body.documentId} | file={body.filename}"
        )

        # Step 1: Node passes only a short-lived signed GET URL for live uploads.
        if body.downloadUrl:
            file_bytes = await download_original(body.downloadUrl)
        else:
            try:
                file_bytes = base64.b64decode(body.file_b64, validate=True)
            except Exception as exc:
                raise ValueError("Invalid base64 file data") from exc
        # C3: stop before extraction and paid embedding calls.
        if hashlib.sha256(file_bytes).hexdigest() in body.knownHashes:
            raise EmptyDocumentError("This file is already uploaded in this session.")
        validate_document_bytes(file_bytes, body.mimetype)

        # Step 2: Route to correct extractor
        mimetype = body.mimetype
        vision_stats = None

        page_count = check_page_limit(file_bytes, mimetype)

        if mimetype == "application/pdf":
            logger.info("Using PDF extractor.")
            text = extract_pdf(file_bytes)
            if body.visionConsent:
                text, vision_stats = await enhance_scanned_pdf(file_bytes, text)

        elif mimetype == "application/vnd.openxmlformats-officedocument.presentationml.presentation":
            logger.info("Using PPTX extractor.")
            text = extract_pptx(file_bytes)

        elif mimetype == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            logger.info("Using DOCX extractor.")
            text = extract_docx(file_bytes)

        elif mimetype in ("text/plain", "text/markdown"):
            logger.info("Using plain text extractor.")
            text = extract_text(file_bytes)

        elif mimetype in ("image/png", "image/jpeg"):
            logger.info("Using image OCR extractor.")
            text = extract_image(file_bytes, mimetype)
            page_count = 1
            if body.visionConsent:
                text, vision_stats = await enhance_scanned_image(file_bytes, mimetype, text)

        else:
            logger.error(f"Unsupported mimetype: {mimetype}")
            raise ValueError(f"Unsupported mimetype: {mimetype}")

        if not text or not text.strip():
            logger.warning("No text extracted from document.")
            raise EmptyDocumentError(EMPTY_DOCUMENT_REASON)

        logger.info(f"Text extraction complete. Length: {len(text)} characters.")

        # Formula symbols in the typed evaluation PDF survive extraction. Avoid
        # free-form model rewriting here: it can silently alter equations and
        # would consume Groq quota for every upload.

        # Step 4: Chunk text
        chunk_records = chunk_elements(elements_from_text(text), body.filename)
        chunks = [record["text"] for record in chunk_records]

        if not chunks:
            logger.warning("Chunking produced no chunks.")
            raise EmptyDocumentError(EMPTY_DOCUMENT_REASON)

        logger.info(f"Chunking complete: {len(chunks)} chunks created.")

        section_summaries, document_summary = await build_summary_tree(chunk_records, body.filename)
        all_records = [*chunk_records, *section_summaries,
                       {"text": f"{body.filename} › Document summary\n\n{document_summary}",
                        "chunkType": "summary", "summaryLevel": "document", "sectionPath": ""}]
        chunks = [record["text"] for record in all_records]

        # Step 5: Generate embeddings (F1)
        # embed_chunks returns a list aligned to `chunks`: None marks an empty
        # embedding. Filter (chunk, vector) pairs together so every stored
        # vector stays on its own text.
        raw_vectors = await embed_chunks(chunks)

        if len(raw_vectors) != len(chunks):
            raise ValueError(
                f"Embedding/chunk length mismatch: {len(raw_vectors)} vectors for {len(chunks)} chunks"
            )

        aligned = [(record, v) for record, v in zip(all_records, raw_vectors) if v]

        if not aligned:
            logger.warning("All embeddings were empty after filtering.")
            raise EmptyDocumentError(EMPTY_DOCUMENT_REASON)

        aligned_chunks = [record["text"] for record, _ in aligned]
        aligned_locations = [{k: v for k, v in record.items() if k != "text"} for record, _ in aligned]
        vectors = [v for _, v in aligned]

        dropped = len(chunks) - len(aligned_chunks)
        if dropped:
            logger.warning(f"{dropped} chunks dropped due to empty embeddings.")

        logger.info(f"Embeddings generated: {len(vectors)} vectors | dropped_empty={dropped}")

        # Step 6: Upsert to Pinecone
        stored_count = await upsert_vectors(
            session_id=body.sessionId,
            document_id=body.documentId,
            owner=body.owner,
            filename=body.filename,
            chunks=aligned_chunks,
            locations=aligned_locations,
            vectors=vectors
        )

        logger.info(
            f"Ingest complete | Stored {stored_count} chunks for document={body.documentId}"
        )

        if include_metadata:
            return {
                "chunks_stored": stored_count,
                "page_count": page_count,
                "content_hash": hashlib.sha256(file_bytes).hexdigest(),
                "vision_stats": vision_stats,
                "summary": document_summary,
            }
        return stored_count

    except Exception as e:
        logger.error(f"Ingest pipeline failed: {e}")
        raise


