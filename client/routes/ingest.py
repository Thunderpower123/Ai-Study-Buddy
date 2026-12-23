from fastapi import APIRouter, HTTPException, Request
import re
from schemas.ingest import IngestRequest, IngestResponse
from utils.auth import verify_service_key
from rag.ingest import run_ingest
from utils.errors import EmptyDocumentError, PageLimitError, FileLimitError, InvalidDocumentError, DependencyError

router = APIRouter()


@router.post("/ingest", response_model=IngestResponse)
async def ingest(request: Request, body: IngestRequest):
    """
    Receives a file from Node and runs it through the RAG ingestion pipeline.

    Full pipeline:
        1. Decode base64 file bytes
        2. Route to correct extractor based on mimetype (PDF / PPTX / DOCX)
        3. Chunker splits text into ~500 token chunks with overlap
        4. OpenAI generates an embedding vector for each chunk
        5. All chunks + vectors upserted to Pinecone under sessionId namespace
           (filename stored in metadata for source citations)
        6. Return how many chunks were stored

    Switch between STUB and REAL by toggling the two blocks below.
    Once OPENAI_API_KEY is set in .env, delete the stub block and uncomment real.
    """
    verify_service_key(request)
    if not re.fullmatch(r"[0-9a-f]{64}", body.owner or ""):
        raise HTTPException(status_code=400, detail="Owner token is required")

    # ── REAL PIPELINE (uncomment when OPENAI_API_KEY is configured) ──────────
    # F23: a file with nothing searchable is a client error with a reason, not success.
    try:
        result = await run_ingest(body, include_metadata=True)
    except EmptyDocumentError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except PageLimitError as e:
        raise HTTPException(status_code=413, detail=str(e))
    except FileLimitError as e:
        raise HTTPException(status_code=413, detail=str(e))
    except InvalidDocumentError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except DependencyError:
        raise HTTPException(status_code=502, detail="Object download failed")
    return IngestResponse(
        success=True,
        chunks_stored=result["chunks_stored"],
        page_count=result["page_count"],
        content_hash=result["content_hash"],
        vision_stats=result["vision_stats"],
        summary=result["summary"],
    )

    # ── STUB (delete these 3 lines once you switch to real above) ────────────
    # return IngestResponse(success=True, chunks_stored=0)

