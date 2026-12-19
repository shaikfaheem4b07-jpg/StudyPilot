"""AI service layer: profile resolution, encrypted keys, limits, retries,
call logging with cost estimates, and JSON-mode negotiation.

Every vendor SDK call goes through an adapter from the registry. Nothing else
in the app imports a provider directly.
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai import adapters as _adapters  # noqa: F401  (registers built-in adapters)
from app.ai import crypto, pricing, registry
from app.ai.errors import (
    ContextTooLong,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderConfigurationError,
    ProviderError,
    ProviderInvalidOutput,
    ProviderRateLimited,
    ProviderUnavailable,
)
from app.ai.limits import (
    CircuitBreaker,
    ConcurrencyGuard,
    ConcurrencyLimitReached,
    SlidingWindowLimiter,
)
from app.ai.ssrf import validate_provider_url
from app.ai.types import (
    Capabilities,
    ChatMessage,
    ChatRequest,
    ChatResult,
    ProviderConfig,
    Usage,
)
from app.config import Settings
from app.db import utcnow
from app.errors import AppError, not_found
from app.models import VECTOR_DIMS, AiProviderProfile, AiRun, EmbeddingSpace
from app.rag import embeddings as local_lexical

logger = logging.getLogger("studypilot.ai")

LOCAL_LEXICAL_PROVIDER = local_lexical.PROVIDER
LOCAL_LEXICAL_MODEL = local_lexical.MODEL
LOCAL_LEXICAL_DIM = local_lexical.DIM
EXTRACTIVE_ADAPTER = "local_extractive"
EXTRACTIVE_MODEL = "local-extractive-v1"
EXTRACTIVE_LABEL = "Extractive mode (no AI provider)"

T = TypeVar("T")


# ---------------------------------------------------------------- runtime


@dataclass
class AiRuntime:
    settings: Settings
    transport: httpx.BaseTransport | None = None
    limiter: SlidingWindowLimiter = field(default_factory=SlidingWindowLimiter)
    circuit: CircuitBreaker = field(default_factory=CircuitBreaker)
    concurrency: ConcurrencyGuard = field(default_factory=ConcurrencyGuard)


def make_runtime(settings: Settings, transport: httpx.BaseTransport | None = None) -> AiRuntime:
    return AiRuntime(
        settings=settings,
        transport=transport,
        limiter=SlidingWindowLimiter(60.0),
        circuit=CircuitBreaker(
            settings.ai_circuit_breaker_failures, settings.ai_circuit_breaker_cooldown_seconds
        ),
        concurrency=ConcurrencyGuard(settings.ai_max_concurrent_per_user),
    )


@dataclass
class ResolvedChat:
    kind: str  # "extractive" | "provider"
    adapter_name: str
    model: str
    label: str
    config: ProviderConfig | None = None
    source: str = "builtin"


@dataclass
class ResolvedEmbedding:
    kind: str  # "local_lexical" | "provider"
    adapter_name: str
    model: str
    dim: int | None
    label: str
    config: ProviderConfig | None = None
    profile_id: uuid.UUID | None = None
    source: str = "builtin"


# ---------------------------------------------------------------- profiles


def get_visible_profile(db: Session, profile_id: uuid.UUID, user_id: uuid.UUID) -> AiProviderProfile:
    profile = db.execute(
        select(AiProviderProfile).where(
            AiProviderProfile.id == profile_id,
            or_(AiProviderProfile.owner_id == user_id, AiProviderProfile.owner_id.is_(None)),
        )
    ).scalar_one_or_none()
    if profile is None:
        raise not_found()
    return profile


def profile_config(settings: Settings, profile: AiProviderProfile) -> ProviderConfig:
    key: str | None = None
    if profile.key_ciphertext:
        try:
            key = crypto.decrypt_api_key(profile.key_ciphertext, profile.key_id, settings)
        except crypto.KeyEncryptionError as exc:
            raise AppError(
                409,
                "stored_key_unreadable",
                "The stored API key could not be read. Save the API key again.",
            ) from exc
    base_url = profile.base_url
    if base_url:
        base_url = validate_provider_url(base_url, settings)
    return ProviderConfig(
        adapter=profile.adapter,
        base_url=base_url,
        chat_model=profile.chat_model,
        embedding_model=profile.embedding_model,
        embedding_dim=profile.embedding_dim,
        api_key=key,
        extra=dict(profile.extra or {}),
        profile_id=str(profile.id),
        label=profile.label,
        source="profile",
    )


def validate_profile_fields(
    settings: Settings,
    *,
    adapter_name: str,
    base_url: str | None,
    chat_model: str | None,
    embedding_model: str | None,
    embedding_dim: int | None,
    api_key: str | None,
    has_existing_key: bool,
) -> tuple[str | None, type]:
    cls = registry.adapter_class(adapter_name)
    if cls is None or adapter_name == EXTRACTIVE_ADAPTER:
        raise AppError(422, "invalid_adapter", "Choose a supported AI provider adapter.")
    if chat_model and not cls.supports_chat:
        raise AppError(422, "adapter_not_chat", "This adapter does not support chat models.")
    if embedding_model and not cls.supports_embeddings:
        raise AppError(422, "adapter_not_embeddings", "This adapter does not support embedding models.")
    if embedding_dim is not None:
        if not embedding_model:
            raise AppError(422, "embedding_dim_without_model", "Set an embedding model before its dimension.")
        if embedding_dim not in VECTOR_DIMS:
            raise AppError(
                422,
                "unsupported_embedding_dim",
                "Supported embedding dimensions are 384, 768, 1024, 1536 and 3072.",
            )
    if not chat_model and not embedding_model:
        raise AppError(422, "missing_model", "Add a chat model or an embedding model.")
    if api_key is not None and not cls.uses_key:
        raise AppError(422, "adapter_has_no_key", "This adapter does not use an API key.")
    if cls.uses_key and cls.key_required and not api_key and not has_existing_key:
        raise AppError(422, "api_key_required", "This adapter needs an API key.")
    if api_key is not None and len(api_key) < 8:
        raise AppError(422, "api_key_too_short", "The API key is too short.")
    raw_base = (base_url or "").strip()
    if cls.requires_base_url and not raw_base:
        raise AppError(422, "base_url_required", "This adapter needs a base URL.")
    resolved_base = raw_base or cls.default_base_url
    if resolved_base:
        try:
            resolved_base = validate_provider_url(resolved_base, settings)
        except ProviderBadRequest as exc:
            raise AppError(422, "invalid_provider_url", exc.user_message)
    return resolved_base, cls


# ---------------------------------------------------------------- resolution


def _deployment_chat_config(settings: Settings) -> ProviderConfig | None:
    name = (settings.ai_provider or "").strip()
    if not name or name == EXTRACTIVE_ADAPTER:
        return None
    cls = registry.adapter_class(name)
    if cls is None or not cls.supports_chat:
        logger.warning("AI_PROVIDER does not name a usable chat adapter; using extractive mode")
        return None
    model = (settings.ai_chat_model or "").strip()
    if not model:
        return None
    base_url = (settings.ai_base_url or "").strip() or cls.default_base_url
    if base_url:
        base_url = validate_provider_url(base_url, settings)
    key = settings.ai_api_key.get_secret_value().strip() or None
    return ProviderConfig(
        adapter=name,
        base_url=base_url,
        chat_model=model,
        api_key=key,
        extra={},
        profile_id=None,
        label=cls.label,
        source="deployment",
    )


def _deployment_embedding_config(settings: Settings) -> ProviderConfig | None:
    model = (settings.ai_embedding_model or "").strip()
    if not model:
        return None
    name = (settings.ai_embedding_provider or "").strip() or (settings.ai_provider or "").strip()
    cls = registry.adapter_class(name)
    if cls is None or not cls.supports_embeddings:
        return None
    base_url = (settings.ai_base_url or "").strip() or cls.default_base_url
    if base_url:
        base_url = validate_provider_url(base_url, settings)
    key = settings.ai_api_key.get_secret_value().strip() or None
    dim = settings.ai_embedding_dim or None
    return ProviderConfig(
        adapter=name,
        base_url=base_url,
        embedding_model=model,
        embedding_dim=dim,
        api_key=key,
        extra={},
        profile_id=None,
        label=cls.label,
        source="deployment",
    )


def _resolved_chat_from_profile(settings: Settings, profile: AiProviderProfile, source: str) -> ResolvedChat:
    config = profile_config(settings, profile)
    return ResolvedChat(
        kind="provider",
        adapter_name=profile.adapter,
        model=profile.chat_model or "",
        label=profile.label,
        config=config,
        source=source,
    )


def resolve_chat(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    requested_profile_id: uuid.UUID | None = None,
) -> ResolvedChat:
    """Resolution order: chosen profile, user default, deployment-wide default,
    environment default, local_extractive."""
    if requested_profile_id is not None:
        profile = get_visible_profile(db, requested_profile_id, user_id)
        if not profile.chat_model:
            raise AppError(422, "profile_not_chat_capable", "The chosen AI profile has no chat model.")
        return _resolved_chat_from_profile(settings, profile, "requested")

    user_default = db.execute(
        select(AiProviderProfile)
        .where(
            AiProviderProfile.owner_id == user_id,
            AiProviderProfile.is_default.is_(True),
            AiProviderProfile.chat_model.is_not(None),
        )
        .order_by(AiProviderProfile.created_at)
    ).scalars().first()
    if user_default is not None:
        return _resolved_chat_from_profile(settings, user_default, "default")

    deployment_profile = db.execute(
        select(AiProviderProfile)
        .where(
            AiProviderProfile.owner_id.is_(None),
            AiProviderProfile.is_default.is_(True),
            AiProviderProfile.chat_model.is_not(None),
        )
        .order_by(AiProviderProfile.created_at)
    ).scalars().first()
    if deployment_profile is not None:
        return _resolved_chat_from_profile(settings, deployment_profile, "deployment")

    env_config = _deployment_chat_config(settings)
    if env_config is not None:
        cls = registry.adapter_class(env_config.adapter)
        return ResolvedChat(
            kind="provider",
            adapter_name=env_config.adapter,
            model=env_config.chat_model or "",
            label=cls.label if cls else env_config.adapter,
            config=env_config,
            source="deployment_env",
        )

    return ResolvedChat(
        kind="extractive",
        adapter_name=EXTRACTIVE_ADAPTER,
        model=EXTRACTIVE_MODEL,
        label=EXTRACTIVE_LABEL,
        config=None,
        source="builtin",
    )


def _resolved_embedding_from_profile(
    settings: Settings, profile: AiProviderProfile, source: str
) -> ResolvedEmbedding:
    config = profile_config(settings, profile)
    return ResolvedEmbedding(
        kind="provider",
        adapter_name=profile.adapter,
        model=profile.embedding_model or "",
        dim=profile.embedding_dim,
        label=profile.label,
        config=config,
        profile_id=profile.id,
        source=source,
    )


def resolve_embedding(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    requested_profile_id: uuid.UUID | None = None,
) -> ResolvedEmbedding:
    if requested_profile_id is not None:
        profile = get_visible_profile(db, requested_profile_id, user_id)
        if not profile.embedding_model:
            raise AppError(
                422, "profile_not_embedding_capable", "The chosen AI profile has no embedding model."
            )
        return _resolved_embedding_from_profile(settings, profile, "requested")

    user_default = db.execute(
        select(AiProviderProfile)
        .where(
            AiProviderProfile.owner_id == user_id,
            AiProviderProfile.is_default.is_(True),
            AiProviderProfile.embedding_model.is_not(None),
        )
        .order_by(AiProviderProfile.created_at)
    ).scalars().first()
    if user_default is not None:
        return _resolved_embedding_from_profile(settings, user_default, "default")

    deployment_profile = db.execute(
        select(AiProviderProfile)
        .where(
            AiProviderProfile.owner_id.is_(None),
            AiProviderProfile.is_default.is_(True),
            AiProviderProfile.embedding_model.is_not(None),
        )
        .order_by(AiProviderProfile.created_at)
    ).scalars().first()
    if deployment_profile is not None:
        return _resolved_embedding_from_profile(settings, deployment_profile, "deployment")

    env_config = _deployment_embedding_config(settings)
    if env_config is not None:
        cls = registry.adapter_class(env_config.adapter)
        return ResolvedEmbedding(
            kind="provider",
            adapter_name=env_config.adapter,
            model=env_config.embedding_model or "",
            dim=env_config.embedding_dim,
            label=cls.label if cls else env_config.adapter,
            config=env_config,
            profile_id=None,
            source="deployment_env",
        )

    return ResolvedEmbedding(
        kind="local_lexical",
        adapter_name=LOCAL_LEXICAL_PROVIDER,
        model=LOCAL_LEXICAL_MODEL,
        dim=LOCAL_LEXICAL_DIM,
        label="Local lexical embeddings",
        config=None,
        profile_id=None,
        source="builtin",
    )


# ---------------------------------------------------------------- limits, retries, logging


def breaker_key(config: ProviderConfig) -> str:
    return f"{config.adapter}:{config.profile_id or 'env'}"


def retry_delay(attempt: int, settings: Settings, rng: random.Random | None = None) -> float:
    base = max(0.0, settings.ai_retry_backoff_seconds)
    if base == 0.0:
        return 0.0
    delay = base * (2**attempt)
    jitter = (rng or random).uniform(0.0, delay * 0.5)
    return delay + jitter


def _month_start() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, 1)


def check_monthly_budget(db: Session, settings: Settings, owner_id: uuid.UUID | None) -> None:
    token_cap = settings.ai_user_monthly_token_cap
    spend_cap = settings.ai_user_monthly_spend_cap_usd
    if owner_id is None or (token_cap <= 0 and spend_cap <= 0):
        return
    tokens, spend = db.execute(
        select(
            func.coalesce(func.sum(AiRun.total_tokens), 0),
            func.coalesce(func.sum(AiRun.estimated_cost_usd), 0),
        ).where(AiRun.owner_id == owner_id, AiRun.created_at >= _month_start())
    ).one()
    if token_cap > 0 and int(tokens or 0) >= token_cap:
        raise AppError(429, "monthly_limit_reached", "You have reached your monthly AI usage limit.")
    if spend_cap > 0 and float(spend or 0) >= spend_cap:
        raise AppError(429, "monthly_limit_reached", "You have reached your monthly AI usage limit.")


def pre_call_checks(runtime: AiRuntime, db: Session, owner_id: uuid.UUID | None) -> None:
    settings = runtime.settings
    if owner_id is None:
        return
    if not runtime.limiter.allow(f"ai:{owner_id}", settings.ai_rate_limit_per_minute):
        raise AppError(429, "too_many_requests", "Too many AI requests. Try again shortly.")
    check_monthly_budget(db, settings, owner_id)


def circuit_check(runtime: AiRuntime, config: ProviderConfig) -> None:
    if not runtime.circuit.allow(breaker_key(config)):
        raise ProviderUnavailable(
            "This AI provider is temporarily paused after repeated failures. Try again later.",
            retryable=False,
        )


def log_ai_run(
    db: Session,
    settings: Settings,
    *,
    owner_id: uuid.UUID | None,
    profile_id: str | uuid.UUID | None,
    request_id: str | None,
    kind: str,
    adapter: str,
    model: str | None,
    status: str,
    usage: Usage | None = None,
    latency_ms: int | None = None,
    error_code: str | None = None,
) -> AiRun:
    usage_norm = usage.normalised() if usage is not None else None
    cost = None
    if status == "ok" and usage_norm is not None:
        table = pricing.parse_price_table(settings.ai_price_table)
        cost = pricing.estimate_cost(table, model, usage_norm)
    run = AiRun(
        owner_id=owner_id,
        profile_id=profile_id,
        request_id=request_id,
        kind=kind,
        adapter=adapter,
        model=model,
        status=status,
        error_code=error_code,
        prompt_tokens=usage_norm.prompt_tokens if usage_norm else None,
        completion_tokens=usage_norm.completion_tokens if usage_norm else None,
        total_tokens=usage_norm.total_tokens if usage_norm else None,
        estimated_cost_usd=cost,
        cost_known=cost is not None,
        latency_ms=latency_ms,
    )
    db.add(run)
    return run


def to_app_error(exc: ProviderError) -> AppError:
    headers = {}
    if isinstance(exc, ProviderRateLimited):
        status = 429
        if exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
    elif isinstance(exc, ProviderUnavailable):
        status = 503
    elif isinstance(exc, (ProviderBadRequest, ContextTooLong)):
        status = 422
    else:
        status = 502
    return AppError(status, exc.code, exc.user_message, headers=headers)


def _run_call(
    runtime: AiRuntime,
    db: Session,
    *,
    owner_id: uuid.UUID | None,
    kind: str,
    config: ProviderConfig,
    model: str | None,
    fn: Callable[[], T],
) -> T:
    settings = runtime.settings
    pre_call_checks(runtime, db, owner_id)
    key = breaker_key(config)
    circuit_check(runtime, config)
    started = time.monotonic()
    attempts = max(0, settings.ai_max_retries) + 1
    try:
        with runtime.concurrency.slot(f"ai:{owner_id}"):
            for attempt in range(attempts):
                try:
                    result = fn()
                    runtime.circuit.record_success(key)
                    latency = int((time.monotonic() - started) * 1000)
                    log_ai_run(
                        db,
                        settings,
                        owner_id=owner_id,
                        profile_id=config.profile_id,
                        request_id=None,
                        kind=kind,
                        adapter=config.adapter,
                        model=model,
                        status="ok",
                        usage=getattr(result, "usage", None),
                        latency_ms=latency,
                    )
                    db.commit()
                    return result
                except ProviderError as exc:
                    if exc.retryable and attempt < attempts - 1:
                        time.sleep(retry_delay(attempt, settings))
                        continue
                    raise
    except ConcurrencyLimitReached as exc:
        raise AppError(
            429,
            "too_many_concurrent_requests",
            "Too many AI requests are running at once. Wait a moment and try again.",
        ) from exc
    except ProviderError as exc:
        if exc.retryable or isinstance(exc, (ProviderAuthError, ProviderRateLimited)):
            runtime.circuit.record_failure(key)
        latency = int((time.monotonic() - started) * 1000)
        log_ai_run(
            db,
            settings,
            owner_id=owner_id,
            profile_id=config.profile_id,
            request_id=None,
            kind=kind,
            adapter=config.adapter,
            model=model,
            status="error",
            latency_ms=latency,
            error_code=exc.code,
        )
        db.commit()
        raise


# ---------------------------------------------------------------- chat / embedding calls


def complete_chat(
    runtime: AiRuntime,
    db: Session,
    *,
    owner_id: uuid.UUID | None,
    resolution: ResolvedChat,
    request: ChatRequest,
    kind: str = "chat",
    adapter: Any | None = None,
) -> ChatResult:
    config = resolution.config
    if config is None:
        raise ProviderConfigurationError()
    adapter_obj = adapter or registry.create_adapter(
        resolution.adapter_name, runtime.settings, transport=runtime.transport
    )
    payload = ChatRequest(
        model=resolution.model,
        messages=request.messages,
        temperature=request.temperature,
        max_output_tokens=request.max_output_tokens,
        json_mode=request.json_mode,
    )
    return _run_call(
        runtime,
        db,
        owner_id=owner_id,
        kind=kind,
        config=config,
        model=resolution.model,
        fn=lambda: adapter_obj.complete(config, payload),
    )


def _validate_embedding_vectors(vectors: list[list[float]], configured_dim: int | None) -> int:
    if not vectors:
        raise ProviderInvalidOutput("The embedding provider returned no vectors.")
    dim = len(vectors[0])
    if any(len(vector) != dim for vector in vectors):
        raise ProviderInvalidOutput("The embedding provider returned vectors with different dimensions.")
    if dim not in VECTOR_DIMS:
        raise ProviderBadRequest(
            f"Embedding dimension {dim} is not supported. Supported dimensions are 384, 768, 1024, 1536 and 3072."
        )
    if configured_dim is not None and dim != configured_dim:
        raise ProviderBadRequest(
            f"The embedding model returned {dim}-dimension vectors but the profile is set to {configured_dim}."
        )
    return dim


def embed_with_resolution(
    runtime: AiRuntime,
    db: Session,
    *,
    owner_id: uuid.UUID | None,
    resolution: ResolvedEmbedding,
    texts: list[str],
    kind: str = "document",
) -> list[list[float]]:
    if not texts:
        return []
    if resolution.kind == "local_lexical":
        return [local_lexical.embed_text(text) for text in texts]
    config = resolution.config
    if config is None:
        raise ProviderConfigurationError()
    adapter_obj = registry.create_adapter(
        resolution.adapter_name, runtime.settings, transport=runtime.transport
    )
    vectors = _run_call(
        runtime,
        db,
        owner_id=owner_id,
        kind="embedding",
        config=config,
        model=resolution.model,
        fn=lambda: adapter_obj.embed(config, list(texts), kind),
    )
    _validate_embedding_vectors(vectors, resolution.dim)
    return vectors


def embed_for_space_query(
    runtime: AiRuntime,
    db: Session,
    *,
    owner_id: uuid.UUID,
    space: EmbeddingSpace,
    query: str,
) -> list[float] | None:
    """Embed a query in the space's own embedding model. Returns None when no
    usable profile exists for that space (vector search is skipped for it)."""
    if space.provider == LOCAL_LEXICAL_PROVIDER:
        return local_lexical.embed_text(query)
    profile = None
    if space.profile_id is not None:
        profile = db.execute(
            select(AiProviderProfile).where(
                AiProviderProfile.id == space.profile_id,
                or_(AiProviderProfile.owner_id == owner_id, AiProviderProfile.owner_id.is_(None)),
            )
        ).scalar_one_or_none()
    if profile is None:
        profile = db.execute(
            select(AiProviderProfile)
            .where(
                AiProviderProfile.owner_id == owner_id,
                AiProviderProfile.adapter == space.provider,
                AiProviderProfile.embedding_model == space.model,
                or_(
                    AiProviderProfile.embedding_dim == space.dim,
                    AiProviderProfile.embedding_dim.is_(None),
                ),
            )
            .order_by(AiProviderProfile.is_default.desc(), AiProviderProfile.created_at.desc())
        ).scalars().first()
    if profile is None or not profile.embedding_model:
        return None
    config = profile_config(runtime.settings, profile)
    resolution = ResolvedEmbedding(
        kind="provider",
        adapter_name=profile.adapter,
        model=space.model,
        dim=space.dim,
        label=profile.label,
        config=config,
        profile_id=profile.id,
        source="space",
    )
    vectors = embed_with_resolution(
        runtime, db, owner_id=owner_id, resolution=resolution, texts=[query], kind="query"
    )
    return vectors[0] if vectors else None


# ---------------------------------------------------------------- JSON mode negotiation


def generate_structured_json(
    runtime: AiRuntime,
    db: Session,
    *,
    owner_id: uuid.UUID | None,
    resolution: ResolvedChat,
    system_prompt: str,
    user_prompt: str,
    schema_cls: type[BaseModel],
    adapter: Any | None = None,
) -> BaseModel:
    """Ask for JSON matching a Pydantic schema.

    With a JSON-mode-capable provider the request uses JSON mode. Providers
    without JSON mode get a prompt instruction. Invalid output is retried once
    with a repair prompt, then a clear error is returned (never partial data).
    """
    config = resolution.config
    if config is None:
        raise ProviderConfigurationError()
    adapter_obj = adapter or registry.create_adapter(
        resolution.adapter_name, runtime.settings, transport=runtime.transport
    )
    capabilities = adapter_obj.capabilities(config, resolution.model)
    schema_text = json.dumps(schema_cls.model_json_schema(), ensure_ascii=False)
    base_messages = [
        ChatMessage("system", system_prompt),
        ChatMessage(
            "user",
            user_prompt
            + "\n\nReturn ONLY a JSON object that matches this JSON schema "
            + "(no prose, no code fences):\n"
            + schema_text,
        ),
    ]

    def _parse(text: str) -> BaseModel:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned).strip()
        data = json.loads(cleaned)
        return schema_cls.model_validate(data)

    last_reply = ""
    try:
        request = ChatRequest(
            model=resolution.model,
            messages=base_messages,
            temperature=0.0,
            json_mode=bool(capabilities.json_mode),
        )
        result = complete_chat(
            runtime, db, owner_id=owner_id, resolution=resolution, request=request, kind="json", adapter=adapter_obj
        )
        last_reply = result.text
        return _parse(result.text)
    except (ValueError, ValidationError):
        pass

    repair_messages = base_messages + [
        ChatMessage("assistant", last_reply[:4000]),
        ChatMessage(
            "user",
            "Your previous reply was not valid JSON for the schema. Reply again with ONLY valid JSON.",
        ),
    ]
    try:
        repair_request = ChatRequest(
            model=resolution.model,
            messages=repair_messages,
            temperature=0.0,
            json_mode=bool(capabilities.json_mode),
        )
        repair_result = complete_chat(
            runtime,
            db,
            owner_id=owner_id,
            resolution=resolution,
            request=repair_request,
            kind="json",
            adapter=adapter_obj,
        )
        return _parse(repair_result.text)
    except (ValueError, ValidationError) as exc:
        raise ProviderInvalidOutput() from exc


# ---------------------------------------------------------------- profile testing / models / rotation


def _profile_resolution(profile: AiProviderProfile, config: ProviderConfig, kind: str) -> Any:
    if kind == "chat":
        return ResolvedChat(
            kind="provider",
            adapter_name=profile.adapter,
            model=profile.chat_model or "",
            label=profile.label,
            config=config,
            source="test",
        )
    return ResolvedEmbedding(
        kind="provider",
        adapter_name=profile.adapter,
        model=profile.embedding_model or "",
        dim=profile.embedding_dim,
        label=profile.label,
        config=config,
        profile_id=profile.id,
        source="test",
    )


def test_profile(
    runtime: AiRuntime, db: Session, *, requester_id: uuid.UUID, profile: AiProviderProfile
) -> dict:
    """Tiny chat + embedding call; reports capabilities, latency and a safe error."""
    config = profile_config(runtime.settings, profile)
    adapter_obj = registry.create_adapter(profile.adapter, runtime.settings, transport=runtime.transport)
    result: dict = {"profile_id": str(profile.id), "key_last4": profile.key_last4, "chat": None, "embedding": None}

    if profile.chat_model:
        part: dict = {
            "ok": False,
            "model": profile.chat_model,
            "latency_ms": None,
            "capabilities": None,
            "dim": None,
            "error": None,
        }
        started = time.monotonic()
        try:
            capabilities = adapter_obj.capabilities(config, profile.chat_model)
            part["capabilities"] = capabilities.as_dict()
            request = ChatRequest(
                model=profile.chat_model,
                messages=[ChatMessage("user", "Reply with OK.")],
                temperature=0.0,
                max_output_tokens=8,
            )
            _run_call(
                runtime,
                db,
                owner_id=requester_id,
                kind="test",
                config=config,
                model=profile.chat_model,
                fn=lambda: adapter_obj.complete(config, request),
            )
            part["ok"] = True
        except ProviderError as exc:
            part["error"] = {"code": exc.code, "message": exc.user_message}
        except AppError as exc:
            part["error"] = {"code": exc.code, "message": exc.message}
        part["latency_ms"] = int((time.monotonic() - started) * 1000)
        result["chat"] = part

    if profile.embedding_model:
        part = {
            "ok": False,
            "model": profile.embedding_model,
            "latency_ms": None,
            "capabilities": None,
            "dim": None,
            "error": None,
        }
        started = time.monotonic()
        try:
            resolution = _profile_resolution(profile, config, "embedding")
            vectors = embed_with_resolution(
                runtime, db, owner_id=requester_id, resolution=resolution, texts=["studypilot test"], kind="document"
            )
            dim = len(vectors[0])
            part["dim"] = dim
            if profile.embedding_dim is None:
                profile.embedding_dim = dim
                db.commit()
            part["ok"] = True
        except ProviderError as exc:
            part["error"] = {"code": exc.code, "message": exc.user_message}
        except AppError as exc:
            part["error"] = {"code": exc.code, "message": exc.message}
        part["latency_ms"] = int((time.monotonic() - started) * 1000)
        result["embedding"] = part

    return result


def list_profile_models(
    runtime: AiRuntime, db: Session, *, requester_id: uuid.UUID, profile: AiProviderProfile
) -> dict:
    config = profile_config(runtime.settings, profile)
    adapter_obj = registry.create_adapter(profile.adapter, runtime.settings, transport=runtime.transport)
    models = _run_call(
        runtime,
        db,
        owner_id=requester_id,
        kind="models",
        config=config,
        model=profile.chat_model or profile.embedding_model,
        fn=lambda: adapter_obj.list_models(config),
    )
    if models is None:
        return {
            "profile_id": str(profile.id),
            "adapter": profile.adapter,
            "supported": False,
            "free_text": True,
            "models": [],
            "message": "This provider does not expose a model list. Type the model name.",
        }
    return {
        "profile_id": str(profile.id),
        "adapter": profile.adapter,
        "supported": True,
        "free_text": False,
        "models": models,
        "message": None,
    }


def rotate_stored_keys(db: Session, settings: Settings) -> int:
    """Re-encrypt stored provider keys with the current APP_ENCRYPTION_KEY."""
    current_id = settings.app_encryption_key_id.strip() or "v1"
    rotated = 0
    profiles = db.execute(
        select(AiProviderProfile).where(AiProviderProfile.key_ciphertext.is_not(None))
    ).scalars().all()
    for profile in profiles:
        if profile.key_id == current_id:
            continue
        plaintext = crypto.decrypt_api_key(profile.key_ciphertext, profile.key_id, settings)
        ciphertext, key_id = crypto.encrypt_api_key(plaintext, settings)
        profile.key_ciphertext = ciphertext
        profile.key_id = key_id
        rotated += 1
    db.commit()
    return rotated
