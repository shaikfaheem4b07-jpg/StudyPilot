"""Document upload, processing status, rename/delete, reprocess, pages, summary."""
from __future__ import annotations

import hashlib
import uuid

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select

from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession, get_owned_or_404, require_ready_document
from app.errors import AppError
from app.ai.service import get_visible_profile
from app.models import Document, DocumentChunk, DocumentPage, ProcessingJob, Subject
from app.rag.answering import summarize_document
from app.rag.jobs import enqueue_ingest_job, enqueue_reembed_job, process_job_by_id
from app.schemas import (
    DocumentDetailOut,
    DocumentListOut,
    DocumentOut,
    DocumentReembedRequest,
    DocumentRenameRequest,
    JobOut,
    PageMetaOut,
    PageOut,
    SummaryOut,
)

router = APIRouter(prefix="/documents", tags=["documents"])


async def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    parts: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(413, "file_too_large", "The file is larger than the upload limit.")
        parts.append(chunk)
    return b"".join(parts)


def _clean_filename(name: str | None) -> str:
    cleaned = (name or "").replace("\\", "/").split("/")[-1].strip()
    return cleaned[:255] or "document.pdf"


def _latest_job(db, document_id: uuid.UUID) -> ProcessingJob | None:
    return db.execute(
        select(ProcessingJob)
        .where(ProcessingJob.document_id == document_id)
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _detail(db, document: Document) -> DocumentDetailOut:
    pages = db.execute(
        select(DocumentPage.page_number, DocumentPage.char_count)
        .where(DocumentPage.document_id == document.id)
        .order_by(DocumentPage.page_number)
    ).all()
    chunk_count = db.execute(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == document.id)
    ).scalar_one()
    job = _latest_job(db, document.id)
    base = DocumentOut.model_validate(document).model_dump()
    return DocumentDetailOut(
        **base,
        pages=[PageMetaOut(page_number=number, char_count=chars) for number, chars in pages],
        chunk_count=chunk_count,
        job=JobOut.model_validate(job) if job is not None else None,
    )


@router.post("", status_code=202, response_model=DocumentOut)
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    auth: CurrentAuth,
    db: DbSession,
    file: UploadFile = File(...),
    subject_id: uuid.UUID | None = Form(default=None),
):
    settings = request.app.state.settings
    storage = request.app.state.storage

    data = await _read_upload(file, settings.max_upload_bytes)
    if not data:
        raise AppError(400, "empty_file", "The uploaded file is empty.")
    if data[:5] != b"%PDF-":
        raise AppError(415, "unsupported_file_type", "Only PDF files are supported.")
    if subject_id is not None:
        get_owned_or_404(db, Subject, subject_id, auth.user.id)

    stored_name = storage.save_bytes(data, ".pdf")
    document = Document(
        owner_id=auth.user.id,
        subject_id=subject_id,
        filename=_clean_filename(file.filename),
        stored_name=stored_name,
        content_type="application/pdf",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        status="queued",
    )
    db.add(document)
    db.flush()
    job = enqueue_ingest_job(db, document)
    record_audit(
        db,
        "document.upload",
        actor_user_id=auth.user.id,
        entity_type="document",
        entity_id=document.id,
        meta={"size_bytes": len(data)},
    )
    db.commit()

    if settings.job_runner == "inline":
        background_tasks.add_task(
            process_job_by_id, request.app.state.engine, settings, job.id, request.app.state.ai_runtime
        )
    return document


@router.get("", response_model=DocumentListOut)
def list_documents(
    auth: CurrentAuth,
    db: DbSession,
    status: str | None = Query(default=None),
    subject_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    filters = [Document.owner_id == auth.user.id]
    if status is not None:
        filters.append(Document.status == status)
    if subject_id is not None:
        filters.append(Document.subject_id == subject_id)
    total = db.execute(select(func.count()).select_from(Document).where(*filters)).scalar_one()
    items = list(
        db.execute(
            select(Document)
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        ).scalars()
    )
    return DocumentListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/{document_id}", response_model=DocumentDetailOut)
def get_document(document_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    return _detail(db, document)


@router.get("/{document_id}/pages/{page_number}", response_model=PageOut)
def get_document_page(document_id: uuid.UUID, page_number: int, auth: CurrentAuth, db: DbSession):
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    page = db.execute(
        select(DocumentPage).where(
            DocumentPage.document_id == document.id, DocumentPage.page_number == page_number
        )
    ).scalar_one_or_none()
    if page is None:
        raise AppError(404, "not_found", "Page not found.")
    return PageOut(
        document_id=document.id,
        page_number=page.page_number,
        text=page.text,
        char_count=page.char_count,
    )


@router.patch("/{document_id}", response_model=DocumentOut)
def rename_document(
    document_id: uuid.UUID, payload: DocumentRenameRequest, auth: CurrentAuth, db: DbSession
):
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    document.filename = payload.filename
    document.updated_at = utcnow()
    record_audit(db, "document.rename", actor_user_id=auth.user.id, entity_type="document", entity_id=document.id)
    db.commit()
    return document


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DbSession):
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    stored_name = document.stored_name
    record_audit(db, "document.delete", actor_user_id=auth.user.id, entity_type="document", entity_id=document.id)
    db.delete(document)
    db.commit()
    request.app.state.storage.delete(stored_name)
    return None


@router.post("/{document_id}/reprocess", status_code=202, response_model=DocumentOut)
def reprocess_document(
    document_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    auth: CurrentAuth,
    db: DbSession,
):
    settings = request.app.state.settings
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    job = enqueue_ingest_job(db, document)
    record_audit(db, "document.reprocess", actor_user_id=auth.user.id, entity_type="document", entity_id=document.id)
    db.commit()
    if settings.job_runner == "inline":
        background_tasks.add_task(
            process_job_by_id, request.app.state.engine, settings, job.id, request.app.state.ai_runtime
        )
    return document


@router.post("/{document_id}/reembed", status_code=202, response_model=JobOut)
def reembed_document(
    document_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    auth: CurrentAuth,
    db: DbSession,
    payload: DocumentReembedRequest | None = None,
):
    """Queue a re-embed job using a chosen (or the default) embedding profile.
    Old vectors stay valid until the new ones replace them."""
    settings = request.app.state.settings
    document = get_owned_or_404(db, Document, document_id, auth.user.id)
    profile_id = payload.profile_id if payload is not None else None
    if profile_id is not None:
        profile = get_visible_profile(db, profile_id, auth.user.id)
        if not profile.embedding_model:
            raise AppError(422, "profile_not_embedding_capable", "The chosen AI profile has no embedding model.")
    job = enqueue_reembed_job(db, document, profile_id=profile_id)
    record_audit(db, "document.reembed", actor_user_id=auth.user.id, entity_type="document", entity_id=document.id)
    db.commit()
    if settings.job_runner == "inline":
        background_tasks.add_task(
            process_job_by_id, request.app.state.engine, settings, job.id, request.app.state.ai_runtime
        )
    return job


@router.post("/{document_id}/summary", response_model=SummaryOut)
def document_summary(document_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    document = require_ready_document(db, document_id, auth.user.id)
    result = summarize_document(db, document)
    return SummaryOut(**result)
