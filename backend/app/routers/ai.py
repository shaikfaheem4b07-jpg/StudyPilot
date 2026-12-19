"""AI provider profile endpoints: create/list/update/delete, test, models.

API keys are write-only. No endpoint ever returns a key or its ciphertext;
responses show only key_last4.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Query, Request
from sqlalchemy import or_, select, update

from app.ai import crypto, registry
from app.ai.errors import ProviderError
from app.ai.service import (
    get_visible_profile,
    list_profile_models,
    test_profile,
    to_app_error,
    validate_profile_fields,
)
from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession
from app.errors import AppError, not_found
from app.models import AiProviderProfile
from app.schemas import (
    AiModelsOut,
    AiProfileCreateRequest,
    AiProfileListOut,
    AiProfileOut,
    AiProfileUpdateRequest,
    AiTestResultOut,
)

router = APIRouter(prefix="/ai", tags=["ai"])


def _profile_out(profile: AiProviderProfile) -> AiProfileOut:
    return AiProfileOut(
        id=profile.id,
        owner_scope="deployment" if profile.owner_id is None else "user",
        label=profile.label,
        adapter=profile.adapter,
        base_url=profile.base_url,
        chat_model=profile.chat_model,
        embedding_model=profile.embedding_model,
        embedding_dim=profile.embedding_dim,
        has_key=bool(profile.key_ciphertext),
        key_last4=profile.key_last4,
        is_default=profile.is_default,
        extra=profile.extra,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def _get_profile(db, profile_id: uuid.UUID, user_id: uuid.UUID) -> AiProviderProfile:
    profile = db.execute(
        select(AiProviderProfile).where(AiProviderProfile.id == profile_id)
    ).scalar_one_or_none()
    if profile is None or (profile.owner_id is not None and profile.owner_id != user_id):
        raise not_found()
    return profile


def _require_owner(profile: AiProviderProfile) -> None:
    if profile.owner_id is None:
        raise AppError(
            403,
            "deployment_profile_read_only",
            "This AI profile is managed by the deployment and cannot be changed.",
        )


def _validate_extra(extra: dict | None) -> None:
    if extra is None:
        return
    if not isinstance(extra, dict):
        raise AppError(422, "invalid_extra", "Extra settings must be a JSON object.")
    try:
        raw = json.dumps(extra)
    except (TypeError, ValueError) as exc:
        raise AppError(422, "invalid_extra", "Extra settings must be valid JSON.") from exc
    if len(raw) > 2000:
        raise AppError(422, "invalid_extra", "Extra settings are too large.")


def _store_key(profile: AiProviderProfile, api_key: str | None, settings) -> None:
    if api_key is None:
        return
    if not crypto.encryption_configured(settings):
        raise AppError(
            503, "encryption_not_configured", "API key storage is not configured on this server."
        )
    ciphertext, key_id = crypto.encrypt_api_key(api_key, settings)
    profile.key_ciphertext = ciphertext
    profile.key_id = key_id
    profile.key_last4 = crypto.key_last4(api_key)


def _unset_other_defaults(db, user_id: uuid.UUID, profile: AiProviderProfile) -> None:
    """Only profiles that compete for the same capability lose their default
    flag, so a chat-only default and an embedding-only default can coexist."""
    competing = []
    if profile.chat_model:
        competing.append(AiProviderProfile.chat_model.is_not(None))
    if profile.embedding_model:
        competing.append(AiProviderProfile.embedding_model.is_not(None))
    if not competing:
        return
    stmt = update(AiProviderProfile).where(
        AiProviderProfile.owner_id == user_id,
        AiProviderProfile.is_default.is_(True),
        or_(*competing),
    )
    if profile.id is not None:
        stmt = stmt.where(AiProviderProfile.id != profile.id)
    db.execute(stmt.values(is_default=False).execution_options(synchronize_session=False))


@router.get("/adapters")
def list_adapters(auth: CurrentAuth):
    return {"adapters": registry.adapter_info()}


@router.post("/profiles", status_code=201, response_model=AiProfileOut)
def create_profile(payload: AiProfileCreateRequest, request: Request, auth: CurrentAuth, db: DbSession):
    settings = request.app.state.ai_runtime.settings
    _validate_extra(payload.extra)
    base_url, _cls = validate_profile_fields(
        settings,
        adapter_name=payload.adapter,
        base_url=payload.base_url,
        chat_model=payload.chat_model,
        embedding_model=payload.embedding_model,
        embedding_dim=payload.embedding_dim,
        api_key=payload.api_key,
        has_existing_key=False,
    )
    profile = AiProviderProfile(
        owner_id=auth.user.id,
        label=payload.label,
        adapter=payload.adapter,
        base_url=base_url,
        chat_model=payload.chat_model,
        embedding_model=payload.embedding_model,
        embedding_dim=payload.embedding_dim,
        extra=payload.extra,
        is_default=False,
    )
    _store_key(profile, payload.api_key, settings)
    if payload.is_default:
        _unset_other_defaults(db, auth.user.id, profile)
        profile.is_default = True
    db.add(profile)
    db.flush()
    record_audit(
        db,
        "ai_profile.create",
        actor_user_id=auth.user.id,
        entity_type="ai_profile",
        entity_id=profile.id,
        meta={"adapter": profile.adapter},
    )
    db.commit()
    return _profile_out(profile)


@router.get("/profiles", response_model=AiProfileListOut)
def list_profiles(auth: CurrentAuth, db: DbSession):
    profiles = list(
        db.execute(
            select(AiProviderProfile)
            .where(
                or_(AiProviderProfile.owner_id == auth.user.id, AiProviderProfile.owner_id.is_(None))
            )
            .order_by(AiProviderProfile.created_at, AiProviderProfile.id)
        ).scalars()
    )
    return AiProfileListOut(items=[_profile_out(p) for p in profiles], total=len(profiles))


@router.get("/profiles/{profile_id}", response_model=AiProfileOut)
def get_profile(profile_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    return _profile_out(_get_profile(db, profile_id, auth.user.id))


@router.patch("/profiles/{profile_id}", response_model=AiProfileOut)
def update_profile(
    profile_id: uuid.UUID, payload: AiProfileUpdateRequest, request: Request, auth: CurrentAuth, db: DbSession
):
    settings = request.app.state.ai_runtime.settings
    profile = _get_profile(db, profile_id, auth.user.id)
    _require_owner(profile)
    fields = payload.model_fields_set

    label = payload.label if payload.label is not None else profile.label
    base_url = payload.base_url if "base_url" in fields else profile.base_url
    chat_model = payload.chat_model if "chat_model" in fields else profile.chat_model
    embedding_model = (
        payload.embedding_model if "embedding_model" in fields else profile.embedding_model
    )
    embedding_dim = payload.embedding_dim if "embedding_dim" in fields else profile.embedding_dim
    extra = payload.extra if "extra" in fields else profile.extra
    api_key = payload.api_key if "api_key" in fields else None

    _validate_extra(extra)
    resolved_base, _cls = validate_profile_fields(
        settings,
        adapter_name=profile.adapter,
        base_url=base_url,
        chat_model=chat_model,
        embedding_model=embedding_model,
        embedding_dim=embedding_dim,
        api_key=api_key,
        has_existing_key=bool(profile.key_ciphertext),
    )
    profile.label = label
    profile.base_url = resolved_base
    profile.chat_model = chat_model
    profile.embedding_model = embedding_model
    profile.embedding_dim = embedding_dim
    profile.extra = extra
    _store_key(profile, api_key, settings)
    if "is_default" in fields and payload.is_default is not None:
        if payload.is_default:
            _unset_other_defaults(db, auth.user.id, profile)
        profile.is_default = payload.is_default
    profile.updated_at = utcnow()
    record_audit(
        db,
        "ai_profile.update",
        actor_user_id=auth.user.id,
        entity_type="ai_profile",
        entity_id=profile.id,
    )
    db.commit()
    return _profile_out(profile)


@router.delete("/profiles/{profile_id}", status_code=204)
def delete_profile(profile_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    profile = _get_profile(db, profile_id, auth.user.id)
    _require_owner(profile)
    record_audit(
        db,
        "ai_profile.delete",
        actor_user_id=auth.user.id,
        entity_type="ai_profile",
        entity_id=profile.id,
        meta={"adapter": profile.adapter},
    )
    db.delete(profile)
    db.commit()
    return None


@router.post("/profiles/{profile_id}/test", response_model=AiTestResultOut)
def test_profile_endpoint(
    profile_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DbSession
):
    runtime = request.app.state.ai_runtime
    profile = get_visible_profile(db, profile_id, auth.user.id)
    try:
        return test_profile(runtime, db, requester_id=auth.user.id, profile=profile)
    except ProviderError as exc:
        raise to_app_error(exc)


@router.get("/models", response_model=AiModelsOut)
def models_endpoint(
    request: Request,
    auth: CurrentAuth,
    db: DbSession,
    profile_id: uuid.UUID = Query(...),
):
    runtime = request.app.state.ai_runtime
    profile = get_visible_profile(db, profile_id, auth.user.id)
    try:
        return list_profile_models(runtime, db, requester_id=auth.user.id, profile=profile)
    except ProviderError as exc:
        raise to_app_error(exc)
