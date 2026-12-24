from fastapi import APIRouter, HTTPException, Request
from schemas.delete import DeleteNamespaceRequest, DeleteNamespaceResponse
from utils.auth import verify_service_key
from rag.vector_store import delete_namespace
from cache.redis_client import delete_chat_history
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


@router.post("/delete-namespace", response_model=DeleteNamespaceResponse)
async def delete_namespace_route(request: Request, body: DeleteNamespaceRequest):
    """
    Deletes the entire Pinecone namespace for a session.

    Called by Node's session.controller.js on DELETE /api/sessions/:id.
    Wipes all vectors for every document in the session in one shot.

    Node calls this BEFORE deleting the Session document from MongoDB
    so we always have the sessionId available.
    """
    verify_service_key(request)

    try:
        await delete_namespace(body.sessionId)
        await delete_chat_history(body.sessionId)
        logger.info(f"Namespace deleted successfully: {body.sessionId}")
        return DeleteNamespaceResponse(
            success=True,
            message=f"Namespace '{body.sessionId}' deleted."
        )
    except Exception as e:
        logger.error(f"Failed to delete namespace {body.sessionId}: {e}")
        # F9: a real error status, so Node aborts and keeps the MongoDB data for a retry
        raise HTTPException(status_code=502, detail="Could not delete the session's vectors.")
