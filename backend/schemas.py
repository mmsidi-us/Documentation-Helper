from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from config import settings


def _validate_department(value: str) -> str:
    """Ensure department matches one of the allowed company departments."""
    cleaned = value.strip()
    if cleaned not in settings.allowed_departments:
        raise ValueError(f"Department must be one of {settings.allowed_departments}")
    return cleaned


class TokenRequest(BaseModel):
    """Login request payload."""

    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """JWT access token response."""

    access_token: str
    token_type: str = "bearer"
    user_id: int
    email: str
    department: str
    role: str


class DocumentCreate(BaseModel):
    """Payload for creating/uploading a department document."""

    title: str = Field(..., min_length=1, max_length=255)
    filename: str = Field(default="document.md", min_length=1, max_length=255)
    content: str = Field(..., min_length=1)
    department: str | None = None

    @field_validator("title", "filename", "content")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        """Reject whitespace-only strings."""
        if not value.strip():
            raise ValueError("Field cannot be empty or whitespace")
        return value.strip()

    @field_validator("department")
    @classmethod
    def check_department(cls, value: str | None) -> str | None:
        """Validate optional department override."""
        if value is None:
            return None
        return _validate_department(value)


class DocumentResponse(BaseModel):
    """Metadata returned for a stored document."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    filename: str
    department: str
    chunk_count: int
    owner_id: int
    created_at: datetime


class DeleteResponse(BaseModel):
    """Response returned after deleting a document."""

    deleted_id: int
    status: str = "deleted"


class Citation(BaseModel):
    """Source chunk citation returned alongside generated answers."""

    doc_id: int
    title: str
    department: str
    chunk_index: int
    snippet: str
    distance: float | None = None


class AskRequest(BaseModel):
    """Question request for the department-scoped RAG endpoint."""

    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=8)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        """Ensure question contains non-whitespace characters."""
        if not value.strip():
            raise ValueError("Question cannot be blank")
        return value.strip()


class AskResponse(BaseModel):
    """Structured RAG response with answer, confidence, and citations."""

    answer: str
    confidence: Literal["high", "medium", "abstain"]
    abstained: bool
    sources: list[Citation]


class HealthResponse(BaseModel):
    """Service health status response."""

    status: str
    database: str
    chromadb: str
    ollama: str
    model: str