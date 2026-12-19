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
    embedding_model: str | None
    embedding_dim: int | None
    created_at: datetime
    updated_at: datetime


class DocumentReembedRequest(BaseModel):
    profile_id: uuid.UUID | None = None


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


# ---------- Quizzes ----------


class QuizGenerateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    subject_id: uuid.UUID | None = None
    question_count: int = Field(default=5, ge=3, le=20)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class QuizStatsOut(BaseModel):
    attempts: int
    best_percent: int | None
    last_percent: int | None


class QuizQuestionOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    prompt: str
    options: list[str]
    filename: str
    page: int


class QuizOut(BaseModel):
    id: uuid.UUID
    title: str
    mode: str
    subject_id: uuid.UUID | None
    document_ids: list[uuid.UUID]
    question_count: int
    created_at: datetime
    stats: QuizStatsOut


class QuizDetailOut(QuizOut):
    questions: list[QuizQuestionOut]


class QuizListOut(BaseModel):
    items: list[QuizOut]
    total: int


class QuizAnswerRequest(BaseModel):
    question_id: uuid.UUID
    selected_index: int = Field(ge=0, le=20)


class QuizAttemptRequest(BaseModel):
    answers: list[QuizAnswerRequest] = Field(min_length=1, max_length=50)


class QuizResultOut(BaseModel):
    question_id: uuid.UUID
    ordinal: int
    prompt: str
    options: list[str]
    selected_index: int
    correct_index: int
    is_correct: bool
    explanation: str
    document_id: uuid.UUID | None
    filename: str
    page: int
    snippet: str


class QuizAttemptOut(BaseModel):
    id: uuid.UUID
    quiz_id: uuid.UUID
    score_correct: int
    score_total: int
    percent: int
    created_at: datetime
    results: list[QuizResultOut]


# ---------- Flashcards ----------


class DeckGenerateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    subject_id: uuid.UUID | None = None
    card_count: int = Field(default=10, ge=5, le=50)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class CardCreateRequest(BaseModel):
    front: str = Field(min_length=1, max_length=500)
    back: str = Field(min_length=1, max_length=2000)

    @field_validator("front", "back")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value


class FlashcardOut(BaseModel):
    id: uuid.UUID
    front: str
    back: str
    document_id: uuid.UUID | None
    filename: str | None
    page: int | None
    snippet: str | None
    ease_factor: float
    interval_days: int
    repetitions: int
    lapses: int
    due_at: datetime
    last_reviewed_at: datetime | None


class DeckOut(BaseModel):
    id: uuid.UUID
    title: str
    subject_id: uuid.UUID | None
    document_ids: list[uuid.UUID]
    created_at: datetime
    cards_total: int
    due_count: int


class DeckDetailOut(DeckOut):
    cards: list[FlashcardOut]


class DeckListOut(BaseModel):
    items: list[DeckOut]
    total: int


class QueueCardOut(FlashcardOut):
    deck_id: uuid.UUID
    deck_title: str


class ReviewQueueOut(BaseModel):
    items: list[QueueCardOut]
    total: int


class ReviewRequest(BaseModel):
    quality: int = Field(ge=0, le=5)


class ReviewOut(BaseModel):
    id: uuid.UUID
    card_id: uuid.UUID
    deck_id: uuid.UUID
    deck_title: str
    front: str
    rating: int
    reviewed_at: datetime
    interval_days: int
    ease_factor: float
    due_at: datetime


class ReviewHistoryOut(BaseModel):
    items: list[ReviewOut]
    total: int


class CardReviewOut(BaseModel):
    card: FlashcardOut
    review: ReviewOut


class MasteryItemOut(BaseModel):
    subject_id: uuid.UUID | None
    subject_name: str
    quiz_attempts: int
    quiz_correct: int
    quiz_total: int
    quiz_percent: int | None
    reviews: int
    review_successes: int
    review_lapses: int
    cards_total: int
    cards_due: int
    mastery_percent: int | None


class MasteryOut(BaseModel):
    items: list[MasteryItemOut]
    threshold: int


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
    ai_profile_id: uuid.UUID | None = None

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


# ---------- AI provider profiles ----------


def _strip_or_none(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class AiProfileCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    adapter: str = Field(min_length=1, max_length=40)
    base_url: str | None = Field(default=None, max_length=500)
    chat_model: str | None = Field(default=None, max_length=120)
    embedding_model: str | None = Field(default=None, max_length=120)
    embedding_dim: int | None = None
    # Write-only: never returned by any endpoint.
    api_key: str | None = Field(default=None, max_length=500)
    extra: dict | None = None
    is_default: bool = False

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Label cannot be empty.")
        return value

    @field_validator("base_url", "chat_model", "embedding_model")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return _strip_or_none(value)

    @field_validator("api_key")
    @classmethod
    def _clean_key(cls, value: str | None) -> str | None:
        return _strip_or_none(value)


class AiProfileUpdateRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    chat_model: str | None = Field(default=None, max_length=120)
    embedding_model: str | None = Field(default=None, max_length=120)
    embedding_dim: int | None = None
    api_key: str | None = Field(default=None, max_length=500)
    extra: dict | None = None
    is_default: bool | None = None

    @field_validator("label", "base_url", "chat_model", "embedding_model", "api_key")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return _strip_or_none(value)


class AiProfileOut(BaseModel):
    id: uuid.UUID
    owner_scope: str
    label: str
    adapter: str
    base_url: str | None
    chat_model: str | None
    embedding_model: str | None
    embedding_dim: int | None
    has_key: bool
    key_last4: str | None
    is_default: bool
    extra: dict | None
    created_at: datetime
    updated_at: datetime


class AiProfileListOut(BaseModel):
    items: list[AiProfileOut]
    total: int


class AiTestPartOut(BaseModel):
    ok: bool
    model: str | None
    latency_ms: int | None
    capabilities: dict | None
    dim: int | None
    error: dict | None


class AiTestResultOut(BaseModel):
    profile_id: uuid.UUID
    key_last4: str | None
    chat: AiTestPartOut | None
    embedding: AiTestPartOut | None


class AiModelsOut(BaseModel):
    profile_id: uuid.UUID
    adapter: str
    supported: bool
    free_text: bool
    models: list[str]
    message: str | None


# ---------- Exam predictor ----------


class ExamPredictionRequest(BaseModel):
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    limit: int = Field(default=8, ge=1, le=20)


class ExamEvidenceOut(BaseModel):
    document_id: uuid.UUID
    filename: str
    page: int
    snippet: str


class ExamTopicOut(BaseModel):
    topic: str
    paper_count: int
    page_count: int
    mentions: int
    confidence: str
    basis: str
    evidence: list[ExamEvidenceOut]


class ExamPaperOut(BaseModel):
    document_id: uuid.UUID
    filename: str


class ExamPredictionOut(BaseModel):
    items: list[ExamTopicOut]
    paper_count: int
    papers: list[ExamPaperOut]
    flags: list[str]
    disclaimer: str


# ---------- Mind maps ----------


class MindMapCreateRequest(BaseModel):
    document_id: uuid.UUID
    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class MindMapUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    graph: dict


class MindMapOut(BaseModel):
    id: uuid.UUID
    title: str
    document_id: uuid.UUID | None
    graph: dict
    created_at: datetime
    updated_at: datetime


class MindMapListOut(BaseModel):
    items: list[MindMapOut]
    total: int


# ---------- Formula solver ----------


class FormulaSolveRequest(BaseModel):
    formula: str = Field(min_length=1, max_length=300)
    solve_for: str | None = Field(default=None, max_length=40)
    values: dict[str, float] = Field(default_factory=dict)

    @field_validator("formula")
    @classmethod
    def _clean_formula(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Type a formula first.")
        return value

    @field_validator("solve_for")
    @classmethod
    def _clean_target(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class FormulaSolutionOut(BaseModel):
    value: float
    exact: str
    approx: bool


class FormulaSolveOut(BaseModel):
    formula: str
    solve_for: str | None
    kind: str
    value: float | None
    exact: str | None
    solutions: list[FormulaSolutionOut]
    steps: list[str]
    note: str
