"""Registration, login, logout and current-user endpoints."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession
from app.errors import AppError
from app.models import Profile, User, UserSession
from app.schemas import LoginRequest, MeOut, RegisterRequest
from app.security import (
    LoginThrottle,
    dummy_verify,
    generate_session_token,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _set_session_cookie(response: Response, settings, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=int(settings.session_ttl_hours * 3600),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _create_session(db, settings, user_id, user_agent: str | None) -> str:
    token, token_hash = generate_session_token()
    now = utcnow()
    db.add(
        UserSession(
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(hours=settings.session_ttl_hours),
            user_agent=(user_agent or "")[:200] or None,
        )
    )
    return token


def _me(user: User, profile: Profile | None) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=profile.display_name if profile is not None else None,
        created_at=user.created_at,
    )


@router.post("/register", status_code=201, response_model=MeOut)
def register(payload: RegisterRequest, request: Request, response: Response, db: DbSession):
    settings = request.app.state.settings
    existing = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing is not None:
        raise AppError(409, "email_taken", "An account with this email already exists.")

    user = User(email=payload.email, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "email_taken", "An account with this email already exists.")

    display_name = payload.display_name or payload.email.split("@")[0][:80]
    profile = Profile(user_id=user.id, display_name=display_name)
    db.add(profile)
    token = _create_session(db, settings, user.id, request.headers.get("user-agent"))
    record_audit(db, "auth.register", actor_user_id=user.id, entity_type="user", entity_id=user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "email_taken", "An account with this email already exists.")
    _set_session_cookie(response, settings, token)
    return _me(user, profile)


@router.post("/login", response_model=MeOut)
def login(payload: LoginRequest, request: Request, response: Response, db: DbSession):
    settings = request.app.state.settings
    throttle: LoginThrottle = request.app.state.login_throttle
    key = f"{_client_ip(request)}|{payload.email}"
    retry_after = throttle.blocked_seconds(key)
    if retry_after is not None:
        raise AppError(
            429,
            "too_many_attempts",
            "Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if user is None or not user.is_active:
        dummy_verify(payload.password)
        valid, needs_rehash = False, False
    else:
        valid, needs_rehash = verify_password(user.password_hash, payload.password)

    if not valid:
        throttle.record_failure(key)
        record_audit(db, "auth.login_failed", actor_user_id=user.id if user else None)
        db.commit()
        raise AppError(401, "invalid_credentials", "Email or password is incorrect.")

    # Session rotation: revoke the session presented with this request, if any.
    raw_cookie = request.cookies.get(settings.session_cookie_name)
    if raw_cookie:
        previous = db.execute(
            select(UserSession).where(
                UserSession.token_hash == hash_token(raw_cookie),
                UserSession.revoked_at.is_(None),
            )
        ).scalar_one_or_none()
        if previous is not None:
            previous.revoked_at = utcnow()

    if needs_rehash:
        user.password_hash = hash_password(payload.password)
    throttle.reset(key)
    token = _create_session(db, settings, user.id, request.headers.get("user-agent"))
    profile = db.execute(select(Profile).where(Profile.user_id == user.id)).scalar_one_or_none()
    record_audit(db, "auth.login", actor_user_id=user.id, entity_type="user", entity_id=user.id)
    db.commit()
    _set_session_cookie(response, settings, token)
    return _me(user, profile)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DbSession):
    settings = request.app.state.settings
    raw_cookie = request.cookies.get(settings.session_cookie_name)
    if raw_cookie:
        session = db.execute(
            select(UserSession).where(UserSession.token_hash == hash_token(raw_cookie))
        ).scalar_one_or_none()
        if session is not None and session.revoked_at is None:
            session.revoked_at = utcnow()
            record_audit(
                db, "auth.logout", actor_user_id=session.user_id, entity_type="session", entity_id=session.id
            )
            db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return None


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, auth: CurrentAuth, db: DbSession):
    settings = request.app.state.settings
    now = utcnow()
    sessions = db.execute(
        select(UserSession).where(
            UserSession.user_id == auth.user.id, UserSession.revoked_at.is_(None)
        )
    ).scalars().all()
    for session in sessions:
        session.revoked_at = now
    record_audit(db, "auth.logout_all", actor_user_id=auth.user.id, entity_type="user", entity_id=auth.user.id)
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return None


@router.get("/me", response_model=MeOut)
def me(auth: CurrentAuth, db: DbSession):
    profile = db.execute(select(Profile).where(Profile.user_id == auth.user.id)).scalar_one_or_none()
    return _me(auth.user, profile)
