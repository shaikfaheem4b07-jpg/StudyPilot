"""DB-backed job queue, document ingestion and re-embedding pipeline."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.errors import ProviderError
from app.ai.service import (
    LOCAL_LEXICAL_PROVIDER,
    AiRuntime,
    embed_with_resolution,
    make_runtime,
    resolve_embedding,
)
from app.audit import record_audit
from app.config import Settings
from app.db import utcnow
from app.errors import AppError
from app.models import (
    VECTOR_MODELS,
    AiProviderProfile,
    Document,
    DocumentChunk,
    DocumentPage,
    EmbeddingSpace,
    ProcessingJob,
)
from app.rag.chunking import chunk_document
from app.rag.errors import MSG_FILE_MISSING, MSG_SCANNED_OR_EMPTY, IngestError
from app.rag.extract import extract_pdf
from app.rag.vector_store import get_or_create_space, vector_model
from app.storage import LocalStorage

logger = logging.getLogger("studypilot.jobs")
ACTIVE_STATUSES = ("queued", "running")


def _active_job(db: Session, document_id: uuid.UUID) -> ProcessingJob | None:
    return db.execute(
        select(ProcessingJob).where(
            ProcessingJob.document_id == document_id,
            ProcessingJob.status.in_(ACTIVE_STATUSES),
        )
    ).scalars().first()


def enqueue_ingest_job(
    db: Session, document: Document, *, max_attempts: int = 3, allow_active: bool = False
) -> ProcessingJob:
    active = _active_job(db, document.id)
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


def enqueue_reembed_job(
    db: Session,
    document: Document,
    *,
    profile_id: uuid.UUID | None = None,
    max_attempts: int = 1,
) -> ProcessingJob:
    """Queue a re-embed job. The document stays ready with its old vectors
    until the new vectors replace them in one transaction. A failed re-embed
    is not auto-retried; the provider call itself uses AI_MAX_RETRIES, and the
    user can start a new re-embed job when the provider is healthy again."""
    if document.status != "ready":
        raise AppError(409, "document_not_ready", "Only processed documents can be re-embedded.")
    active = _active_job(db, document.id)
    if active is not None:
        raise AppError(409, "processing_in_progress", "This document already has a queued processing job.")
    job = ProcessingJob(
        document_id=document.id,
        owner_id=document.owner_id,
        kind="reembed",
        status="queued",
        max_attempts=max_attempts,
        params={"profile_id": str(profile_id)} if profile_id is not None else None,
    )
    db.add(job)
    db.flush()
    return job


def _clear_derived_rows(db: Session, document_id: uuid.UUID) -> None:
    old_chunk_ids = select(DocumentChunk.id).where(DocumentChunk.document_id == document_id)
    for vector_cls in VECTOR_MODELS.values():
        db.execute(delete(vector_cls).where(vector_cls.chunk_id.in_(old_chunk_ids)))
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
    db.flush()


def _space_and_vectors(
    runtime: AiRuntime,
    db: Session,
    settings: Settings,
    document: Document,
    texts: list[str],
    profile_id: uuid.UUID | None = None,
) -> tuple[EmbeddingSpace, list[list[float]], int]:
    resolution = resolve_embedding(db, settings, document.owner_id, profile_id)
    vectors = embed_with_resolution(
        runtime,
        db,
        owner_id=document.owner_id,
        resolution=resolution,
        texts=texts,
        kind="document",
    )
    if not vectors:
        raise IngestError("scanned_or_empty", MSG_SCANNED_OR_EMPTY)
    dim = len(vectors[0])
    provider = LOCAL_LEXICAL_PROVIDER if resolution.kind == "local_lexical" else resolution.adapter_name
    space = get_or_create_space(
        db,
        provider=provider,
        model=resolution.model,
        dim=dim,
        profile_id=resolution.profile_id,
        semantic=resolution.kind == "provider",
    )
    if resolution.profile_id is not None:
        profile = db.get(AiProviderProfile, resolution.profile_id)
        if profile is not None and profile.embedding_dim is None:
            profile.embedding_dim = dim
    return space, vectors, dim


def _ingest_document(runtime: AiRuntime, db: Session, settings: Settings, document: Document) -> None:
    storage = LocalStorage(settings.upload_dir)
    path = storage.path(document.stored_name)
    if not path.is_file():
        raise IngestError("file_missing", MSG_FILE_MISSING)

    document.status = "processing"
    document.failure_code = None
    document.failure_message = None
    db.commit()

    pages = extract_pdf(path)
    specs = chunk_document(pages)
    if not specs:
        raise IngestError("scanned_or_empty", MSG_SCANNED_OR_EMPTY)

    space, vectors, dim = _space_and_vectors(
        runtime, db, settings, document, [spec.text for spec in specs]
    )

    _clear_derived_rows(db, document.id)
    for page in pages:
        db.add(
            DocumentPage(
                document_id=document.id,
                page_number=page.page_number,
                text=page.text,
                char_count=len(page.text),
            )
        )
    vector_cls = vector_model(dim)
    for spec, vector in zip(specs, vectors):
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
        db.add(vector_cls(chunk_id=chunk.id, space_id=space.id, vector=vector))

    document.page_count = len(pages)
    document.embedding_space_id = space.id
    document.embedding_model = space.model
    document.embedding_dim = dim
    document.status = "ready"
    document.failure_code = None
    document.failure_message = None
    document.updated_at = utcnow()
    db.commit()


def _reembed_document(
    runtime: AiRuntime, db: Session, settings: Settings, document: Document, params: dict | None
) -> None:
    if document.status != "ready":
        raise IngestError("document_not_ready", "Only processed documents can be re-embedded.")
    chunks = list(
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
    )
    if not chunks:
        raise IngestError("document_not_ready", "This document has no text chunks to re-embed.")

    profile_id = None
    if params and params.get("profile_id"):
        profile_id = uuid.UUID(str(params["profile_id"]))

    # Compute every new vector before touching stored vectors. Any provider
    # error here leaves the document and its old vectors unchanged.
    space, vectors, dim = _space_and_vectors(
        runtime, db, settings, document, [chunk.text for chunk in chunks], profile_id
    )

    chunk_ids = [chunk.id for chunk in chunks]
    vector_cls = vector_model(dim)
    try:
        for old_cls in VECTOR_MODELS.values():
            db.execute(delete(old_cls).where(old_cls.chunk_id.in_(chunk_ids)))
        for chunk, vector in zip(chunks, vectors):
            chunk.embedding_space_id = space.id
            db.add(vector_cls(chunk_id=chunk.id, space_id=space.id, vector=vector))
        document.embedding_space_id = space.id
        document.embedding_model = space.model
        document.embedding_dim = dim
        document.updated_at = utcnow()
        db.commit()
    except Exception:
        db.rollback()
        raise


def process_job_by_id(
    engine, settings: Settings, job_id: uuid.UUID, runtime: AiRuntime | None = None
) -> None:
    """Claim one queued job by id and run it (inline runner and worker)."""
    runtime = runtime or make_runtime(settings)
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
    run_claimed_job(engine, settings, job_id, runtime=runtime)


def run_claimed_job(engine, settings: Settings, job_id: uuid.UUID, runtime: AiRuntime | None = None) -> None:
    runtime = runtime or make_runtime(settings)
    with Session(engine) as db:
        job = db.get(ProcessingJob, job_id)
        if job is None or job.status != "running":
            return
        kind = job.kind
        document = db.get(Document, job.document_id)
        is_ingest = kind != "reembed"
        audit_action = "document.processing_failed" if is_ingest else "document.reembed_failed"
        try:
            if document is None:
                raise IngestError("document_missing", "The document was deleted before processing finished.")
            if kind == "reembed":
                _reembed_document(runtime, db, settings, document, job.params)
            else:
                _ingest_document(runtime, db, settings, document)
            job = db.get(ProcessingJob, job_id)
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
            _fail_job(
                db, job_id, exc.code, exc.message, retry=False,
                mark_document_failed=is_ingest, audit_action=audit_action,
            )
        except ProviderError as exc:
            db.rollback()
            _fail_job(
                db, job_id, exc.code, exc.user_message, retry=bool(exc.retryable),
                mark_document_failed=is_ingest, audit_action=audit_action,
            )
        except Exception:
            # Log metadata only. Never log document text or secrets.
            logger.exception("Unexpected error while processing job %s", job_id)
            db.rollback()
            _fail_job(
                db, job_id, "processing_error",
                "Processing failed because of a server error.", retry=True,
                mark_document_failed=is_ingest, audit_action=audit_action,
            )


def _fail_job(
    db: Session,
    job_id: uuid.UUID,
    code: str,
    user_message: str,
    *,
    retry: bool,
    mark_document_failed: bool,
    audit_action: str,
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
        if mark_document_failed:
            document.status = "queued"
        db.commit()
        return

    job.status = "failed"
    job.error_code = code
    job.error_message = user_message
    job.finished_at = now
    if document is not None:
        if mark_document_failed:
            document.status = "failed"
            document.failure_code = code
            document.failure_message = user_message
            document.page_count = None
            document.updated_at = now
        record_audit(
            db,
            audit_action,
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
