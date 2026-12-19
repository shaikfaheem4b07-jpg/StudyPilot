"""Owner-scoped subjects."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.models import Subject
from app.schemas import (
    SubjectCreateRequest,
    SubjectListOut,
    SubjectOut,
    SubjectUpdateRequest,
)

router = APIRouter(prefix="/subjects", tags=["subjects"])


@router.post("", status_code=201, response_model=SubjectOut)
def create_subject(payload: SubjectCreateRequest, auth: CurrentAuth, db: DbSession):
    subject = Subject(owner_id=auth.user.id, name=payload.name, description=payload.description)
    db.add(subject)
    db.flush()
    record_audit(db, "subject.create", actor_user_id=auth.user.id, entity_type="subject", entity_id=subject.id)
    db.commit()
    return subject


@router.get("", response_model=SubjectListOut)
def list_subjects(
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    base = select(Subject).where(Subject.owner_id == auth.user.id)
    total = db.execute(
        select(func.count()).select_from(Subject).where(Subject.owner_id == auth.user.id)
    ).scalar_one()
    items = list(
        db.execute(
            base.order_by(Subject.created_at.desc(), Subject.id.desc()).limit(limit).offset(offset)
        ).scalars()
    )
    return SubjectListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/{subject_id}", response_model=SubjectOut)
def get_subject(subject_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    return get_owned_or_404(db, Subject, subject_id, auth.user.id)


@router.patch("/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: uuid.UUID, payload: SubjectUpdateRequest, auth: CurrentAuth, db: DbSession
):
    subject = get_owned_or_404(db, Subject, subject_id, auth.user.id)
    if payload.name is not None:
        subject.name = payload.name
    if "description" in payload.model_fields_set:
        subject.description = payload.description
    subject.updated_at = utcnow()
    record_audit(db, "subject.update", actor_user_id=auth.user.id, entity_type="subject", entity_id=subject.id)
    db.commit()
    return subject


@router.delete("/{subject_id}", status_code=204)
def delete_subject(subject_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    subject = get_owned_or_404(db, Subject, subject_id, auth.user.id)
    record_audit(db, "subject.delete", actor_user_id=auth.user.id, entity_type="subject", entity_id=subject.id)
    db.delete(subject)
    db.commit()
    return None
