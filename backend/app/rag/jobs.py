"""DB-backed job queue and document ingestion pipeline.

Inline mode runs jobs in the API process (development). External mode runs
`python -m app.rag.worker` as a separate process.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.config import Settings
from app.db import utcnow
from app.errors import AppError
from app.models import ChunkVector, Document, DocumentChunk, DocumentPage, ProcessingJob
from app.rag.chunking import chunk_document
from app.rag.embeddings import embed_text, get_or_create_space
from app.rag.errors import MSG_FILE_MISSING, IngestError
from app.rag.extract import extract_pdf
from app.storage import LocalStorage

logger = logging.getLogger("studypilot.jobs")
ACTIVE_STATUSES = ("queued", "running")


def enqueue_ingest_job(
    db: Session, document: Document, *, max_attempts: int = 3, allow_active: bool = False
) -> ProcessingJob:
    active = db.execute(
        select(ProcessingJob).where(
            ProcessingJob.document_id == document.id,
            ProcessingJob.status.in_(ACTIVE_STATUSES),
        )
    ).scalars().first()
    if active is not None and not allow_active:
        raise AppError(409, "processing_in_progress", "This document is already queued for processing.")
    job = ProcessingJob(
        document_id=document.id,
        owner_id=document.owner_id,
        kind="ingest",
        status="queued",
        max_attempts=max_attempts,
    )
    document.status = "queued"
    document.failure_code = None
    document.failure_message = None
    db.add(job)
    db.flush()
    return job


def _clear_derived_rows(db: Session, document_id: uuid.UUID) -> None:
    old_chunk_ids = select(DocumentChunk.id).where(DocumentChunk.document_id == document_id)
    db.execute(delete(ChunkVector).where(ChunkVector.chunk_id.in_(old_chunk_ids)))
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
    db.flush()


def _ingest_document(db: Session, settings: Settings, document: Document) -> None:
    storage = LocalStorage(settings.upload_dir)
    path = storage.path(document.stored_name)
    if not path.is_file():
        raise IngestError("file_missing", MSG_FILE_MISSING)

    document.status = "processing"
    document.failure_code = None
    document.failure_message = None
    db.commit()

    pages = extract_pdf(path)

    _clear_derived_rows(db, document.id)
    space = get_or_create_space(db)
    specs = chunk_document(pages)
    for page in pages:
        db.add(
            DocumentPage(
                document_id=document.id,
                page_number=page.page_number,
                text=page.text,
                char_count=len(page.text),
            )
        )
    for spec in specs:
        chunk = DocumentChunk(
            document_id=document.id,
            owner_id=document.owner_id,
            page_number=spec.page_number,
            chunk_index=spec.chunk_index,
            text=spec.text,
            char_count=len(spec.text),
            embedding_space_id=space.id,
        )
        db.add(chunk)
        db.flush()
        db.add(ChunkVector(chunk_id=chunk.id, space_id=space.id, vector=embed_text(spec.text)))

    document.page_count = len(pages)
    document.embedding_space_id = space.id
    document.status = "ready"
    document.failure_code = None
    document.failure_message = None
    document.updated_at = utcnow()
    db.commit()


def process_job_by_id(engine, settings: Settings, job_id: uuid.UUID) -> None:
    """Claim one queued job by id and run it (used by inline runner and worker)."""
    worker_id = f"worker-{uuid.uuid4().hex[:10]}"
    with Session(engine) as db:
        job = db.get(ProcessingJob, job_id)
        if job is None or job.status != "queued":
            return
        job.status = "running"
        job.attempts += 1
        job.locked_by = worker_id
        job.locked_at = utcnow()
        job.updated_at = utcnow()
        db.commit()
    run_claimed_job(engine, settings, job_id)


def run_claimed_job(engine, settings: Settings, job_id: uuid.UUID) -> None:
    with Session(engine) as db:
        job = db.get(ProcessingJob, job_id)
        if job is None or job.status != "running":
            return
        document = db.get(Document, job.document_id)
        try:
            if document is None:
                raise IngestError("document_missing", "The document was deleted before processing finished.")
            _ingest_document(db, settings, document)
            job = db.get(ProcessingJob, job_id)
            document = db.get(Document, job.document_id)
            job.status = "done"
            job.error_code = None
            job.error_message = None
            job.finished_at = utcnow()
            job.updated_at = utcnow()
            job.locked_by = None
            job.locked_at = None
            db.commit()
        except IngestError as exc:
            db.rollback()
            _fail_job(db, job_id, exc.code, exc.message, retry=False)
        except Exception:
            # Log metadata only. Never log document text or secrets.
            logger.exception("Unexpected error while processing job %s", job_id)
            db.rollback()
            _fail_job(db, job_id, "processing_error", "Processing failed because of a server error.", retry=True)


def _fail_job(
    db: Session, job_id: uuid.UUID, code: str, user_message: str, *, retry: bool
) -> None:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        return
    document = db.get(Document, job.document_id)
    now = utcnow()
    job.locked_by = None
    job.locked_at = None
    job.updated_at = now

    if retry and job.attempts < job.max_attempts and document is not None:
        job.status = "queued"
        job.error_code = code
        job.error_message = "Processing failed because of a server error. The job will be retried."
        document.status = "queued"
        db.commit()
        return

    job.status = "failed"
    job.error_code = code
    job.error_message = user_message
    job.finished_at = now
    if document is not None:
        document.status = "failed"
        document.failure_code = code
        document.failure_message = user_message
        document.page_count = None
        document.updated_at = now
        record_audit(
            db,
            "document.processing_failed",
            actor_user_id=document.owner_id,
            entity_type="document",
            entity_id=document.id,
            meta={"code": code},
        )
    db.commit()


def claim_next_job(db: Session, worker_id: str) -> uuid.UUID | None:
    stmt = (
        select(ProcessingJob)
        .where(ProcessingJob.status == "queued")
        .order_by(ProcessingJob.created_at, ProcessingJob.id)
        .limit(1)
    )
    if db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.execute(stmt).scalars().first()
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_by = worker_id
    job.locked_at = utcnow()
    job.updated_at = utcnow()
    db.commit()
    return job.id
