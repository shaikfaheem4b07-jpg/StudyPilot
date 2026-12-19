"""Shared FastAPI dependencies and ownership helpers."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Iterator, TypeVar

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.errors import AppError, not_found, unauthorized
from app.models import User, UserSession
from app.security import hash_token

T = TypeVar("T")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
    finally:
        session.close()


@dataclass
class AuthContext:
    user: User
    session: UserSession


def get_auth_context(request: Request, db: Session) -> AuthContext:
    settings: Settings = request.app.state.settings
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        raise unauthorized()
    token_hash = hash_token(raw)
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == token_hash)
    ).first()
    if row is None:
        raise unauthorized()
    session, user = row
    now = utcnow()
    if session.revoked_at is not None or session.expires_at <= now or not user.is_active:
        raise unauthorized()
    # Light-touch activity tracking (one write per minute at most).
    if session.last_seen_at is None or (now - session.last_seen_at).total_seconds() > 60:
        session.last_seen_at = now
        db.commit()
    return AuthContext(user=user, session=session)


def current_auth(
    request: Request, db: Annotated[Session, Depends(get_db)]
) -> AuthContext:
    return get_auth_context(request, db)


CurrentAuth = Annotated[AuthContext, Depends(current_auth)]
DbSession = Annotated[Session, Depends(get_db)]


def get_owned_or_404(db: Session, model: type[T], record_id: uuid.UUID, owner_id: uuid.UUID) -> T:
    """Fetch a record only if it belongs to owner_id; otherwise raise a generic 404.

    Every user-owned table has an `owner_id` column. Other users' records and
    absent records return the same response so record existence is not leaked.
    """
    obj = db.execute(
        select(model).where(model.id == record_id, model.owner_id == owner_id)  # type: ignore[attr-defined]
    ).scalar_one_or_none()
    if obj is None:
        raise not_found()
    return obj


def require_ready_document(db: Session, document_id: uuid.UUID, owner_id: uuid.UUID):
    from app.models import Document

    doc = get_owned_or_404(db, Document, document_id, owner_id)
    if doc.status != "ready":
        raise AppError(409, "document_not_ready", "This document has not finished processing.")
    return doc
