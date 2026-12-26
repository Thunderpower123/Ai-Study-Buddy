from schemas.base import ApiModel as BaseModel
from pydantic import Field


class DeleteNamespaceRequest(BaseModel):
    """
    Body Node sends to POST /delete-namespace when a session is deleted.

    sessionId: The MongoDB session ID whose Pinecone namespace should be wiped.
        Deleting the namespace removes ALL vectors for every document in that session.
        Called by session.controller.js before deleting the Session document.
    """
    sessionId: str = Field(min_length=1, max_length=128, pattern=r"\S")


class DeleteNamespaceResponse(BaseModel):
    success: bool
    message: str = ""


class DeleteDocumentRequest(BaseModel):
    """
    Body Node sends to POST /delete when a single document is deleted.

    sessionId:  The Pinecone namespace to operate within.
    documentId: Filters and deletes only vectors whose metadata.documentId
                matches this value. Other documents in the session are untouched.
    """
    sessionId: str = Field(min_length=1, max_length=128, pattern=r"\S")
    documentId: str = Field(min_length=1, max_length=128, pattern=r"\S")


class DeleteDocumentResponse(BaseModel):
    success: bool
    deleted_count: int = 0
    message: str = ""
