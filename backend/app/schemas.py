"""Pydantic request and response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_text(value: str) -> str:
    return value.strip()


# ---------- Auth / profile ----------


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        email = value.strip().lower()
        local, sep, domain = email.partition("@")
        if not sep or not local or not domain or any(c.isspace() for c in email):
            raise ValueError("Enter a valid email address.")
        return email

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        return value.strip().lower()


class ProfileUpdateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Display name cannot be empty.")
        return value


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    created_at: datetime


# ---------- Subjects ----------


class SubjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty.")
        return value

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SubjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty.")
        return value

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class SubjectListOut(BaseModel):
    items: list[SubjectOut]
    total: int
    limit: int
    offset: int


# ---------- Documents ----------


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    status: str
    attempts: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    subject_id: uuid.UUID | None
    status: str
    failure_code: str | None
    failure_message: str | None
    page_count: int | None
    size_bytes: int
    content_type: str
    embedding_space_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class PageMetaOut(BaseModel):
    page_number: int
    char_count: int


class DocumentDetailOut(DocumentOut):
    pages: list[PageMetaOut]
    chunk_count: int
    job: JobOut | None


class PageOut(BaseModel):
    document_id: uuid.UUID
    page_number: int
    text: str
    char_count: int


class DocumentRenameRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)

    @field_validator("filename")
    @classmethod
    def _clean_filename(cls, value: str) -> str:
        value = value.replace("\\", "/").split("/")[-1].strip()
        if not value:
            raise ValueError("Filename cannot be empty.")
        return value[:255]


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


# ---------- Conversations / chat ----------


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    document_ids: list[uuid.UUID]
    created_at: datetime
    updated_at: datetime


class CitationOut(BaseModel):
    marker: str
    document_id: uuid.UUID
    filename: str
    page: int
    chunk_id: uuid.UUID
    snippet: str


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    provider: str | None
    model: str | None
    citations: list[CitationOut]
    flags: list[str]
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    total: int
    limit: int
    offset: int


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be empty.")
        return value


# ---------- Summary / search ----------


class SummarySentenceOut(BaseModel):
    text: str
    page: int
    marker: str


class SummaryOut(BaseModel):
    document_id: uuid.UUID
    filename: str
    mode: str
    provider: str
    model: str
    sentences: list[SummarySentenceOut]
    note: str


class SearchHitOut(BaseModel):
    document_id: uuid.UUID
    filename: str
    page: int
    chunk_id: uuid.UUID
    snippet: str
    vector_score: float | None
    keyword_score: float
    coverage: float
    score: float


class SearchResultsOut(BaseModel):
    query: str
    mode: str
    note: str
    hits: list[SearchHitOut]
    total: int
