from schemas.base import ApiModel as BaseModel
from pydantic import Field, model_validator
from typing import Literal, Optional, List


class HistoryMessage(BaseModel):
    """One earlier chat message, sent by Node (from MongoDB) to rehydrate an expired cache."""
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=64000)


class Source(BaseModel):
    """
    A single source citation — which file and where in it.
    Node resolves the opaque source key against MongoDB after retrieval.
    Displayed in the chat UI under each AI answer.
    """
    filename: str    # Empty from Python for new vectors; Node fills from MongoDB.
    section: str     # e.g. "Page 12" or "Slide 4"
    sourceKey: Optional[str] = None  # Opaque key resolved to a filename by Node.
    pageStart: Optional[int] = None
    pageEnd: Optional[int] = None
    citation: Optional[int] = None


class UserProfile(BaseModel):
    """
    Academic profile of the student, sent by Node with every query.

    Node fetches UserProfile + StudentDetails from MongoDB and merges them
    into a single profile object before sending here. All fields are Optional
    — not every student will have filled their profile. The prompt builder
    injects whatever is present into the GPT system prompt.

    Fields from UserProfile model:
        branch, year, university, bio, interests, domains

    Fields from StudentDetails model (also sent by Node):
        education, stream, courseBranch
    """
    # From UserProfile
    branch: Optional[str] = None          # e.g. "Electrical Engineering"
    year: Optional[int] = None            # 1, 2, 3, or 4
    university: Optional[str] = None
    interests: Optional[List[str]] = []   # e.g. ["circuits", "machines"]
    domains: Optional[List[str]] = []     # e.g. ["Backend", "Computer Vision"]
    bio: Optional[str] = None
    # From StudentDetails — Node merges these in before sending
    education: Optional[str] = None       # e.g. "UG", "PG", "PhD"
    stream: Optional[str] = None          # e.g. "Engineering"
    courseBranch: Optional[str] = None    # e.g. "Computer Science"


class QueryRequest(BaseModel):
    """
    Shape of the body Node sends to POST /query.

    Node sends snake_case field names (session_id, user_profile).
    Pydantic's model_config with populate_by_name allows both camelCase
    and snake_case to be accepted so either format works.

    question: The student's message from the chat UI.
    sessionId / session_id: Which session to search vectors in (Pinecone namespace).
    userProfile / user_profile: Academic context injected into the GPT system prompt.
        Optional — works fine without it, just not personalized.
    """
    model_config = {"populate_by_name": True}

    question: str = Field(min_length=1, max_length=8000, pattern=r"\S")
    sessionId: Optional[str] = Field(default=None, min_length=1, max_length=128, pattern=r"\S")
    session_id: Optional[str] = Field(default=None, min_length=1, max_length=128, pattern=r"\S")  # Node sends this
    owner: Optional[str] = None  # C1: opaque HMAC token from Node, never a raw user ID.
    userProfile: Optional[UserProfile] = None
    user_profile: Optional[UserProfile] = None  # Node sends this
    # mode hint from the frontend toggle: "grounded" | "general"
    # Python auto-detects mode from keywords but honours this when provided
    mode: Optional[Literal["grounded", "general"]] = None
    # F7: the last few messages from MongoDB (excluding this question). Used only when Redis
    # has no history for the session, e.g. after the 1-hour TTL.
    history: Optional[List[HistoryMessage]] = Field(default=None, max_length=20)
    scopeDocumentKeys: Optional[List[str]] = Field(default=None, max_length=5)
    scopeChapter: Optional[str] = None

    @model_validator(mode="after")
    def valid_aliases(self):
        if not self.get_session_id():
            raise ValueError("Session ID is required")
        if self.sessionId and self.session_id and self.sessionId != self.session_id:
            raise ValueError("Conflicting session IDs")
        if self.userProfile and self.user_profile and self.userProfile != self.user_profile:
            raise ValueError("Conflicting user profiles")
        return self

    def get_history(self) -> List[dict]:
        return [{"role": m.role, "content": m.content} for m in (self.history or [])]

    def get_session_id(self) -> str:
        return self.sessionId or self.session_id or ""

    def get_user_profile(self) -> Optional[UserProfile]:
        return self.userProfile or self.user_profile

    def get_mode_hint(self) -> Optional[str]:
        """Returns the mode hint from Node ("grounded" or "general"), or None."""
        return self.mode


class QueryResponse(BaseModel):
    """
    What we send back to Node after answering a question.

    answer: The GPT-generated response text.
    mode: "grounded" or "extended"
        Grounded = answered strictly from uploaded documents.
        Extended = detected that the student wants deeper explanation,
        so GPT supplemented with general knowledge beyond the notes.
        Node saves this in the Message MongoDB record.
    sources: List of Source citations shown under the answer in the UI.
    confidence: "high", "medium", or "low"
        Derived from Pinecone similarity scores. High = the retrieved
        chunks closely matched the question. Low = weak match, answer
        may be less reliable. Shown as a badge in the chat UI.
    """
    success: bool
    answer: str
    mode: str
    sources: List[Source]
    confidence: Optional[str] = None



