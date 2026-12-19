"""AI provider profile API, key storage/rotation, resolution order, limits,
retries, circuit breaker, budgets and ai_runs cost logging (API level)."""
from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.service import (
    EXTRACTIVE_MODEL,
    resolve_chat,
    resolve_embedding,
    rotate_stored_keys,
)
from app.config import Settings
from app.db import make_engine
from app.errors import AppError
from app.models import AiProviderProfile, AiRun
from tests.ai_fakes import ScriptedProvider
from tests.conftest import new_client, register_user

PUBLIC_BASE = "https://93.184.216.34/v1"
KEY = "sk-profile-secret-1234567890"


def _app(app_factory, provider: ScriptedProvider, **env):
    env.setdefault("AI_RETRY_BACKOFF_SECONDS", "0")
    return app_factory(_ai_transport=provider.transport, **env)


def _payload(**overrides) -> dict:
    payload = {
        "label": "My provider",
        "adapter": "openai_compatible",
        "base_url": PUBLIC_BASE,
        "chat_model": "gpt-test",
        "api_key": KEY,
    }
    payload.update(overrides)
    return payload


def _create(client, **overrides):
    return client.post("/api/v1/ai/profiles", json=_payload(**overrides))


def _assert_no_secret(response):
    assert KEY not in response.text
    assert "api_key" not in response.text
    assert "key_ciphertext" not in response.text
    body = response.json()
    assert "key_ciphertext" not in json.dumps(body)


# ---------- CRUD, encryption at rest ----------


def test_profile_crud_and_key_is_write_only(app_factory, db_session):
    provider = ScriptedProvider()
    app = _app(app_factory, provider)
    client = new_client(app)
    user = register_user(client)

    created = _create(client, embedding_model="embed-test")
    assert created.status_code == 201, created.text
    _assert_no_secret(created)
    profile = created.json()
    assert profile["owner_scope"] == "user"
    assert profile["has_key"] is True
    assert profile["key_last4"] == KEY[-4:]
    assert profile["adapter"] == "openai_compatible"
    assert profile["chat_model"] == "gpt-test"
    assert profile["is_default"] is False

    stored = db_session.execute(
        select(AiProviderProfile).where(AiProviderProfile.id == profile["id"])
    ).scalar_one()
    assert stored.key_ciphertext and stored.key_ciphertext != KEY
    assert KEY not in stored.key_ciphertext
    assert stored.key_last4 == KEY[-4:]
    assert stored.key_id == "v1"
    db_session.expire_all()

    listed = client.get("/api/v1/ai/profiles")
    assert listed.status_code == 200
    _assert_no_secret(listed)
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == profile["id"]

    single = client.get(f"/api/v1/ai/profiles/{profile['id']}")
    assert single.status_code == 200
    _assert_no_secret(single)

    patched = client.patch(
        f"/api/v1/ai/profiles/{profile['id']}",
        json={"label": "Renamed", "chat_model": "gpt-other"},
    )
    assert patched.status_code == 200, patched.text
    _assert_no_secret(patched)
    assert patched.json()["label"] == "Renamed"
    assert patched.json()["chat_model"] == "gpt-other"
    assert patched.json()["has_key"] is True

    # Replace the key: only last4 changes, never the key itself.
    rotated_key = "sk-second-secret-key-9876543210"
    patched = client.patch(
        f"/api/v1/ai/profiles/{profile['id']}", json={"api_key": rotated_key}
    )
    assert patched.status_code == 200
    assert rotated_key not in patched.text
    assert patched.json()["key_last4"] == "3210"
    db_session.expire_all()
    stored = db_session.execute(
        select(AiProviderProfile).where(AiProviderProfile.id == profile["id"])
    ).scalar_one()
    assert stored.key_last4 == "3210"
    assert rotated_key not in stored.key_ciphertext

    deleted = client.delete(f"/api/v1/ai/profiles/{profile['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/ai/profiles/{profile['id']}").status_code == 404


def test_adapter_catalog_endpoint(client):
    register_user(client)
    response = client.get("/api/v1/ai/adapters")
    assert response.status_code == 200
    names = {item["name"] for item in response.json()["adapters"]}
    assert {"local_extractive", "openai_compatible", "anthropic", "gemini", "azure_openai", "local_embeddings"} <= names
    assert "api_key" not in response.text


def test_profile_validation_errors(client):
    register_user(client)
    cases = [
        ({"adapter": "nope"}, "invalid_adapter"),
        ({"adapter": "local_extractive", "chat_model": "x", "api_key": None}, "invalid_adapter"),
        ({"chat_model": None, "embedding_model": None}, "missing_model"),
        ({"base_url": None}, "base_url_required"),
        ({"api_key": None}, None),  # openai_compatible key is optional
        ({"chat_model": None, "embedding_model": "embed-test"}, None),
        ({"embedding_model": "embed-test", "embedding_dim": 777}, "unsupported_embedding_dim"),
        ({"chat_model": None, "embedding_dim": 768}, "embedding_dim_without_model"),
        ({"api_key": "short"}, "api_key_too_short"),
        ({"label": "   "}, None),
    ]
    for overrides, expected_code in cases:
        response = _create(client, **overrides)
        if expected_code is None:
            assert response.status_code in (201, 422), (overrides, response.text)
            continue
        assert response.status_code == 422, (overrides, response.text)
        assert response.json()["error"]["code"] == expected_code, (overrides, response.text)

    # Adapter-specific rules.
    no_key = client.post(
        "/api/v1/ai/profiles",
        json={"label": "Claude", "adapter": "anthropic", "chat_model": "claude-x"},
    )
    assert no_key.status_code == 422
    assert no_key.json()["error"]["code"] == "api_key_required"

    key_for_keyless = client.post(
        "/api/v1/ai/profiles",
        json={
            "label": "Local",
            "adapter": "local_embeddings",
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "api_key": KEY,
        },
    )
    assert key_for_keyless.status_code == 422
    assert key_for_keyless.json()["error"]["code"] == "adapter_has_no_key"

    anthropic_embed = client.post(
        "/api/v1/ai/profiles",
        json={"label": "Claude", "adapter": "anthropic", "embedding_model": "x", "api_key": KEY},
    )
    assert anthropic_embed.status_code == 422
    assert anthropic_embed.json()["error"]["code"] == "adapter_not_embeddings"

    ok = client.post(
        "/api/v1/ai/profiles",
        json={
            "label": "Local embeddings",
            "adapter": "local_embeddings",
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["has_key"] is False
    assert ok.json()["key_last4"] is None


def test_ssrf_private_urls_blocked_on_create_and_update(client, app_factory):
    register_user(client)
    for url in [
        "http://127.0.0.1:8080/v1",
        "http://169.254.169.254/latest",
        "http://10.0.0.8/v1",
        "http://192.168.0.10/v1",
        "ftp://93.184.216.34/v1",
        "https://user:pass@93.184.216.34/v1",
    ]:
        response = _create(client, base_url=url, api_key="sk-test-secret-123456")
        assert response.status_code == 422, (url, response.text)
        assert response.json()["error"]["code"] == "invalid_provider_url", (url, response.text)

    ok = _create(client)
    assert ok.status_code == 201, ok.text
    profile_id = ok.json()["id"]
    bad_update = client.patch(
        f"/api/v1/ai/profiles/{profile_id}", json={"base_url": "http://127.0.0.1:9/v1"}
    )
    assert bad_update.status_code == 422
    assert bad_update.json()["error"]["code"] == "invalid_provider_url"

    # In production plain HTTP is rejected even for a public host.
    prod_app = app_factory(_ai_transport=ScriptedProvider().transport, APP_ENV="production")
    prod_client = new_client(prod_app)
    register_user(prod_client)
    prod_http = _create(prod_client, base_url="http://93.184.216.34/v1", api_key="sk-test-secret-123456")
    assert prod_http.status_code == 422
    assert prod_http.json()["error"]["code"] == "invalid_provider_url"
    prod_https = _create(prod_client, base_url="https://93.184.216.34/v1", api_key="sk-test-secret-123456")
    assert prod_https.status_code == 201, prod_https.text


def test_encryption_not_configured_returns_503(app_factory):
    app = app_factory(_ai_transport=ScriptedProvider().transport, APP_ENCRYPTION_KEY="")
    client = new_client(app)
    register_user(client)
    response = _create(client)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "encryption_not_configured"
    assert KEY not in response.text
    # Keyless profiles still work without an encryption key.
    keyless = client.post(
        "/api/v1/ai/profiles",
        json={
            "label": "No key",
            "adapter": "openai_compatible",
            "base_url": PUBLIC_BASE,
            "chat_model": "local-model",
        },
    )
    assert keyless.status_code == 201, keyless.text
    assert keyless.json()["has_key"] is False


def test_profile_ownership_isolation(app_factory):
    app = _app(app_factory, ScriptedProvider())
    alice = new_client(app)
    bob = new_client(app)
    register_user(alice, email="alice@example.com")
    register_user(bob, email="bob@example.com")
    created = _create(alice)
    assert created.status_code == 201
    profile_id = created.json()["id"]

    assert bob.get("/api/v1/ai/profiles").json()["total"] == 0
    assert bob.get(f"/api/v1/ai/profiles/{profile_id}").status_code == 404
    assert bob.patch(f"/api/v1/ai/profiles/{profile_id}", json={"label": "Mine"}).status_code == 404
    assert bob.delete(f"/api/v1/ai/profiles/{profile_id}").status_code == 404
    assert bob.post(f"/api/v1/ai/profiles/{profile_id}/test").status_code == 404
    assert bob.get(f"/api/v1/ai/models?profile_id={profile_id}").status_code == 404


def test_deployment_wide_profile_is_visible_and_read_only(app_factory, db_session):
    provider = ScriptedProvider()
    app = _app(app_factory, provider)
    client = new_client(app)
    register_user(client)
    deployment = AiProviderProfile(
        owner_id=None,
        label="Deployment default",
        adapter="openai_compatible",
        base_url=PUBLIC_BASE,
        chat_model="gpt-test",
        is_default=True,
    )
    db_session.add(deployment)
    db_session.commit()
    deployment_id = str(deployment.id)

    listed = client.get("/api/v1/ai/profiles")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["owner_scope"] == "deployment"
    assert items[0]["has_key"] is False

    assert client.get(f"/api/v1/ai/profiles/{deployment_id}").status_code == 200
    patch = client.patch(f"/api/v1/ai/profiles/{deployment_id}", json={"label": "Changed"})
    assert patch.status_code == 403
    assert patch.json()["error"]["code"] == "deployment_profile_read_only"
    delete = client.delete(f"/api/v1/ai/profiles/{deployment_id}")
    assert delete.status_code == 403
    assert delete.json()["error"]["code"] == "deployment_profile_read_only"

    # Users can still test a deployment-wide profile.
    tested = client.post(f"/api/v1/ai/profiles/{deployment_id}/test")
    assert tested.status_code == 200, tested.text
    assert tested.json()["chat"]["ok"] is True


def test_defaults_switch_per_capability(app_factory):
    app = _app(app_factory, ScriptedProvider())
    client = new_client(app)
    register_user(client)

    chat1 = _create(client, label="Chat 1", is_default=True).json()
    assert chat1["is_default"] is True
    embed1 = _create(
        client, label="Embed 1", chat_model=None, embedding_model="embed-test", is_default=True
    ).json()
    assert embed1["is_default"] is True
    # Both remain default because they do not compete for the same capability.
    refreshed_chat = client.get(f"/api/v1/ai/profiles/{chat1['id']}").json()
    assert refreshed_chat["is_default"] is True

    chat2 = _create(client, label="Chat 2", is_default=True).json()
    assert chat2["is_default"] is True
    assert client.get(f"/api/v1/ai/profiles/{chat1['id']}").json()["is_default"] is False
    assert client.get(f"/api/v1/ai/profiles/{embed1['id']}").json()["is_default"] is True

    patched = client.patch(f"/api/v1/ai/profiles/{chat1['id']}", json={"is_default": True})
    assert patched.status_code == 200
    assert patched.json()["is_default"] is True
    assert client.get(f"/api/v1/ai/profiles/{chat1['id']}").json()["is_default"] is True
    assert client.get(f"/api/v1/ai/profiles/{chat2['id']}").json()["is_default"] is False
    assert client.get(f"/api/v1/ai/profiles/{embed1['id']}").json()["is_default"] is True

    unset = client.patch(f"/api/v1/ai/profiles/{chat1['id']}", json={"is_default": False})
    assert unset.json()["is_default"] is False


# ---------- test / models endpoints ----------


def test_profile_test_endpoint_reports_capabilities_and_dim(app_factory, db_session):
    provider = ScriptedProvider()
    app = _app(app_factory, provider)
    client = new_client(app)
    user = register_user(client)
    profile = _create(client, embedding_model="embed-test", chat_model="gpt-test").json()
    assert profile["embedding_dim"] is None

    response = client.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert response.status_code == 200, response.text
    assert KEY not in response.text
    result = response.json()
    assert result["key_last4"] == KEY[-4:]
    assert result["chat"]["ok"] is True
    assert result["chat"]["model"] == "gpt-test"
    assert result["chat"]["error"] is None
    assert isinstance(result["chat"]["latency_ms"], int) and result["chat"]["latency_ms"] >= 0
    caps = result["chat"]["capabilities"]
    assert caps["streaming"] is True and caps["json_mode"] is True and caps["vision"] is False
    assert caps["max_context"] == 128000
    assert result["embedding"]["ok"] is True
    assert result["embedding"]["dim"] == 768
    assert result["embedding"]["capabilities"] is None

    # The test call sends a tiny probe, never the key in the URL or body.
    assert len(provider.chat_requests()) == 1
    chat_req = provider.chat_requests()[0]
    assert chat_req["headers"]["authorization"] == f"Bearer {KEY}"
    assert KEY not in chat_req["url"] and KEY.encode() not in chat_req["raw"]
    assert len(provider.embedding_requests()) == 1
    embed_req = provider.embedding_requests()[0]
    assert embed_req["body"]["model"] == "embed-test"
    assert embed_req["body"]["input"] == ["studypilot test"]

    db_session.expire_all()
    stored = db_session.execute(
        select(AiProviderProfile).where(AiProviderProfile.id == profile["id"])
    ).scalar_one()
    assert stored.embedding_dim == 768
    runs = list(db_session.execute(select(AiRun).where(AiRun.owner_id == uuid.UUID(user.id))).scalars())
    assert len(runs) == 2
    kinds = sorted(run.kind for run in runs)
    assert kinds == ["embedding", "test"]
    chat_run = next(run for run in runs if run.kind == "test")
    assert chat_run.status == "ok"
    assert chat_run.adapter == "openai_compatible"
    assert chat_run.model == "gpt-test"
    assert chat_run.profile_id == uuid.UUID(profile["id"])
    assert (chat_run.prompt_tokens, chat_run.completion_tokens, chat_run.total_tokens) == (10, 5, 15)
    assert chat_run.cost_known is False and chat_run.estimated_cost_usd is None
    assert chat_run.latency_ms is not None


def test_profile_extra_vision_capability_is_reported(app_factory):
    provider = ScriptedProvider()
    app = _app(app_factory, provider)
    client = new_client(app)
    register_user(client)
    profile = _create(client, extra={"vision": True, "max_context": 4096}).json()
    result = client.post(f"/api/v1/ai/profiles/{profile['id']}/test").json()
    caps = result["chat"]["capabilities"]
    assert caps["vision"] is True
    assert caps["max_context"] == 4096
    assert profile["extra"] == {"vision": True, "max_context": 4096}


def test_profile_test_endpoint_reports_safe_provider_error(app_factory):
    provider = ScriptedProvider()
    provider.chat_replies = [{"status": 401, "body": f"invalid key {KEY}"}]
    app = _app(app_factory, provider)
    client = new_client(app)
    register_user(client)
    profile = _create(client, embedding_model="embed-test").json()

    response = client.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert response.status_code == 200, response.text
    assert KEY not in response.text
    result = response.json()
    assert result["chat"]["ok"] is False
    assert result["chat"]["error"]["code"] == "provider_auth"
    assert KEY not in result["chat"]["error"]["message"]
    assert result["embedding"]["ok"] is True


def test_models_endpoint_supported_and_unsupported(app_factory, db_session):
    provider = ScriptedProvider(models=("model-b", "model-a"))
    app = _app(app_factory, provider)
    client = new_client(app)
    register_user(client)
    profile = _create(client).json()

    response = client.get(f"/api/v1/ai/models?profile_id={profile['id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["supported"] is True
    assert body["free_text"] is False
    assert body["models"] == ["model-a", "model-b"]
    assert body["adapter"] == "openai_compatible"
    assert len(provider.requests) == 1
    assert provider.requests[0]["method"] == "GET"

    azure = client.post(
        "/api/v1/ai/profiles",
        json={
            "label": "Azure",
            "adapter": "azure_openai",
            "base_url": PUBLIC_BASE,
            "chat_model": "deployment-x",
            "api_key": KEY,
            "extra": {"api_version": "2024-10-21"},
        },
    )
    assert azure.status_code == 201, azure.text
    azure_models = client.get(f"/api/v1/ai/models?profile_id={azure.json()['id']}")
    assert azure_models.status_code == 200
    assert azure_models.json()["supported"] is False
    assert azure_models.json()["free_text"] is True
    assert azure_models.json()["models"] == []
    assert "model name" in azure_models.json()["message"]

    # Provider auth failure surfaces as a normalised HTTP error without details.
    provider.models_status = 401
    failed = client.get(f"/api/v1/ai/models?profile_id={profile['id']}")
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "provider_auth"
    assert KEY not in failed.text

    provider.models_status = 429
    provider.requests.clear()
    limited = client.get(f"/api/v1/ai/models?profile_id={profile['id']}")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "provider_rate_limited"


# ---------- key rotation ----------


def test_key_rotation_reencrypts_with_new_key_id(app_factory, db_session):
    provider = ScriptedProvider()
    app1 = app_factory(_ai_transport=provider.transport)
    client1 = new_client(app1)
    register_user(client1)
    profile = _create(client1).json()
    db_session.expire_all()
    before = db_session.execute(
        select(AiProviderProfile).where(AiProviderProfile.id == profile["id"])
    ).scalar_one()
    old_ciphertext, old_key_id = before.key_ciphertext, before.key_id
    assert old_key_id == "v1"

    app2 = app_factory(
        _ai_transport=provider.transport,
        APP_ENCRYPTION_KEY="master-key-two",
        APP_ENCRYPTION_KEY_ID="k2",
        APP_ENCRYPTION_PREVIOUS_KEYS="v1:unit-test-encryption-key",
    )
    settings2 = app2.state.ai_runtime.settings
    engine = make_engine(app2.state.settings.database_url)
    try:
        with Session(engine) as session:
            rotated = rotate_stored_keys(session, settings2)
        assert rotated == 1
        with Session(engine) as session:
            after = session.execute(
                select(AiProviderProfile).where(AiProviderProfile.id == profile["id"])
            ).scalar_one()
            assert after.key_id == "k2"
            assert after.key_ciphertext != old_ciphertext
            assert KEY not in after.key_ciphertext
            assert after.key_last4 == KEY[-4:]
    finally:
        engine.dispose()

    # Second run is a no-op because the key id already matches.
    with Session(app2.state.engine) as session:
        assert rotate_stored_keys(session, settings2) == 0

    # With the new key only (old key removed) the key still decrypts.
    provider2 = ScriptedProvider()
    app3 = app_factory(
        _ai_transport=provider2.transport,
        APP_ENCRYPTION_KEY="master-key-two",
        APP_ENCRYPTION_KEY_ID="k2",
    )
    client3 = new_client(app3)
    login = client3.post(
        "/api/v1/auth/login",
        json={"email": client1_email(client1), "password": "correct-horse-9"},
    )
    assert login.status_code == 200, login.text
    tested = client3.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert tested.status_code == 200, tested.text
    assert tested.json()["chat"]["ok"] is True
    assert provider2.chat_requests()[0]["headers"]["authorization"] == f"Bearer {KEY}"

    # Without the right key the stored key is unreadable, never shown.
    provider3 = ScriptedProvider()
    app4 = app_factory(
        _ai_transport=provider3.transport,
        APP_ENCRYPTION_KEY="some-other-master-key",
        APP_ENCRYPTION_KEY_ID="k2",
    )
    client4 = new_client(app4)
    login4 = client4.post(
        "/api/v1/auth/login",
        json={"email": client1_email(client1), "password": "correct-horse-9"},
    )
    assert login4.status_code == 200, login4.text
    unreadable = client4.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert unreadable.status_code == 409
    assert unreadable.json()["error"]["code"] == "stored_key_unreadable"
    assert KEY not in unreadable.text
    assert len(provider3.requests) == 0


def client1_email(client) -> str:
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    return me.json()["email"]


# ---------- resolution order ----------


def test_chat_and_embedding_resolution_order(client, db_session):
    user = register_user(client)
    uid = uuid.UUID(user.id)
    settings = Settings(
        app_env="test",
        ai_provider="local_extractive",
        ai_base_url="",
        ai_chat_model="",
        ai_embedding_provider="",
        ai_embedding_model="",
        ai_embedding_dim=0,
    )

    # 1. Built-in fallback.
    resolved = resolve_chat(db_session, settings, uid)
    assert resolved.kind == "extractive"
    assert resolved.adapter_name == "local_extractive"
    assert resolved.model == EXTRACTIVE_MODEL
    embed_resolved = resolve_embedding(db_session, settings, uid)
    assert embed_resolved.kind == "local_lexical"
    assert embed_resolved.dim == 384

    # 2. Environment default.
    env_settings = Settings(
        app_env="test",
        ai_provider="openai_compatible",
        ai_base_url=PUBLIC_BASE,
        ai_chat_model="env-chat-model",
        ai_embedding_model="env-embed-model",
        ai_api_key=KEY,
    )
    resolved = resolve_chat(db_session, env_settings, uid)
    assert resolved.source == "deployment_env"
    assert resolved.adapter_name == "openai_compatible"
    assert resolved.model == "env-chat-model"
    embed_resolved = resolve_embedding(db_session, env_settings, uid)
    assert embed_resolved.source == "deployment_env"
    assert embed_resolved.model == "env-embed-model"

    # 3. Deployment-wide default profile beats the environment.
    deployment = AiProviderProfile(
        owner_id=None,
        label="Deployment",
        adapter="openai_compatible",
        base_url=PUBLIC_BASE,
        chat_model="deploy-chat-model",
        embedding_model="deploy-embed-model",
        is_default=True,
    )
    db_session.add(deployment)
    db_session.commit()
    resolved = resolve_chat(db_session, env_settings, uid)
    assert resolved.source == "deployment"
    assert resolved.model == "deploy-chat-model"
    embed_resolved = resolve_embedding(db_session, env_settings, uid)
    assert embed_resolved.source == "deployment"
    assert embed_resolved.model == "deploy-embed-model"

    # 4. User default profile beats the deployment-wide default.
    user_profile = AiProviderProfile(
        owner_id=uid,
        label="Mine",
        adapter="openai_compatible",
        base_url=PUBLIC_BASE,
        chat_model="user-chat-model",
        embedding_model="user-embed-model",
        is_default=True,
    )
    db_session.add(user_profile)
    db_session.commit()
    resolved = resolve_chat(db_session, env_settings, uid)
    assert resolved.source == "default"
    assert resolved.model == "user-chat-model"
    embed_resolved = resolve_embedding(db_session, env_settings, uid)
    assert embed_resolved.source == "default"
    assert embed_resolved.model == "user-embed-model"

    # 5. Chosen profile beats everything.
    chosen = AiProviderProfile(
        owner_id=uid,
        label="Chosen",
        adapter="openai_compatible",
        base_url=PUBLIC_BASE,
        chat_model="chosen-chat-model",
        embedding_model="chosen-embed-model",
    )
    chat_only = AiProviderProfile(
        owner_id=uid,
        label="Chat only",
        adapter="openai_compatible",
        base_url=PUBLIC_BASE,
        chat_model="chat-only-model",
    )
    db_session.add_all([chosen, chat_only])
    db_session.commit()
    resolved = resolve_chat(db_session, env_settings, uid, chosen.id)
    assert resolved.source == "requested"
    assert resolved.model == "chosen-chat-model"
    embed_resolved = resolve_embedding(db_session, env_settings, uid, chosen.id)
    assert embed_resolved.source == "requested"
    assert embed_resolved.model == "chosen-embed-model"

    with pytest.raises(AppError) as info:
        resolve_embedding(db_session, env_settings, uid, chat_only.id)
    assert info.value.code == "profile_not_embedding_capable"
    with pytest.raises(AppError) as info:
        resolve_chat(db_session, env_settings, uid, uuid.uuid4())
    assert info.value.status_code == 404


# ---------- limits, retries, breaker, budgets, costs ----------


def test_rate_limit_per_user(app_factory):
    provider = ScriptedProvider()
    app = _app(app_factory, provider, AI_RATE_LIMIT_PER_MINUTE="2")
    client = new_client(app)
    register_user(client)
    profile = _create(client).json()
    url = f"/api/v1/ai/models?profile_id={profile['id']}"
    assert client.get(url).status_code == 200
    assert client.get(url).status_code == 200
    third = client.get(url)
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "too_many_requests"
    assert len(provider.requests) == 2


def test_provider_models_rate_limit_maps_to_429(app_factory):
    provider = ScriptedProvider()
    provider.models_status = 429
    app = _app(app_factory, provider, AI_MAX_RETRIES="0")
    client = new_client(app)
    register_user(client)
    profile = _create(client).json()
    response = client.get(f"/api/v1/ai/models?profile_id={profile['id']}")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "provider_rate_limited"


def test_retries_on_retryable_errors_and_not_on_auth(app_factory):
    provider = ScriptedProvider()
    provider.chat_replies = [{"status": 500}, {"status": 503}, {"text": "OK"}]
    app = _app(app_factory, provider, AI_MAX_RETRIES="2", AI_RETRY_BACKOFF_SECONDS="0")
    client = new_client(app)
    register_user(client)
    profile = _create(client).json()
    result = client.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert result.status_code == 200, result.text
    assert result.json()["chat"]["ok"] is True
    assert len(provider.chat_requests()) == 3

    provider2 = ScriptedProvider()
    provider2.chat_replies = [{"status": 401}, {"text": "should not be reached"}]
    app2 = _app(app_factory, provider2, AI_MAX_RETRIES="2")
    client2 = new_client(app2)
    register_user(client2)
    profile2 = _create(client2).json()
    result2 = client2.post(f"/api/v1/ai/profiles/{profile2['id']}/test")
    assert result2.status_code == 200
    assert result2.json()["chat"]["ok"] is False
    assert result2.json()["chat"]["error"]["code"] == "provider_auth"
    assert len(provider2.chat_requests()) == 1


def test_retries_are_bounded_and_report_last_error(app_factory):
    provider = ScriptedProvider()
    provider.chat_replies = [{"status": 500}] * 5
    app = _app(app_factory, provider, AI_MAX_RETRIES="2")
    client = new_client(app)
    register_user(client)
    profile = _create(client).json()
    result = client.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert result.status_code == 200
    assert result.json()["chat"]["ok"] is False
    assert result.json()["chat"]["error"]["code"] == "provider_unavailable"
    assert len(provider.chat_requests()) == 3  # one try + two retries


def test_circuit_breaker_opens_and_skips_provider(app_factory, db_session):
    provider = ScriptedProvider()
    provider.chat_replies = [{"status": 401}, {"status": 401}, {"text": "OK"}]
    app = _app(
        app_factory,
        provider,
        AI_CIRCUIT_BREAKER_FAILURES="2",
        AI_CIRCUIT_BREAKER_COOLDOWN_SECONDS="60",
        AI_MAX_RETRIES="0",
    )
    client = new_client(app)
    user = register_user(client)
    profile = _create(client).json()
    url = f"/api/v1/ai/profiles/{profile['id']}/test"
    first = client.post(url).json()["chat"]
    second = client.post(url).json()["chat"]
    assert first["error"]["code"] == "provider_auth"
    assert second["error"]["code"] == "provider_auth"
    assert len(provider.chat_requests()) == 2

    third = client.post(url).json()["chat"]
    assert third["ok"] is False
    assert third["error"]["code"] == "provider_unavailable"
    assert "paused" in third["error"]["message"]
    assert len(provider.chat_requests()) == 2  # provider was not called again

    db_session.expire_all()
    runs = list(
        db_session.execute(
            select(AiRun).where(AiRun.owner_id == uuid.UUID(user.id), AiRun.status == "error")
        ).scalars()
    )
    assert len(runs) == 2
    assert all(run.error_code == "provider_auth" for run in runs)


def test_monthly_token_cap_blocks_after_usage(app_factory):
    provider = ScriptedProvider()
    app = _app(app_factory, provider, AI_USER_MONTHLY_TOKEN_CAP="1")
    client = new_client(app)
    register_user(client)
    profile = _create(client, embedding_model="embed-test").json()
    result = client.post(f"/api/v1/ai/profiles/{profile['id']}/test")
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["chat"]["ok"] is True  # first call fits: 0 tokens used so far
    assert body["embedding"]["ok"] is False
    assert body["embedding"]["error"]["code"] == "monthly_limit_reached"
    assert len(provider.embedding_requests()) == 0


def test_spend_cap_and_cost_estimate(app_factory, db_session):
    provider = ScriptedProvider()
    price_table = json.dumps({"gpt-test": {"input_per_1m": 1.0, "output_per_1m": 2.0}})
    app = _app(
        app_factory,
        provider,
        AI_PRICE_TABLE=price_table,
        AI_USER_MONTHLY_SPEND_CAP_USD="0.000001",
    )
    client = new_client(app)
    user = register_user(client)
    profile = _create(client).json()
    url = f"/api/v1/ai/profiles/{profile['id']}/test"
    first = client.post(url)
    assert first.status_code == 200
    assert first.json()["chat"]["ok"] is True

    db_session.expire_all()
    run = db_session.execute(
        select(AiRun).where(AiRun.owner_id == uuid.UUID(user.id), AiRun.kind == "test")
    ).scalar_one()
    assert run.status == "ok"
    assert run.cost_known is True
    assert str(run.estimated_cost_usd) == "0.000020"  # (10*1 + 5*2) / 1e6
    assert run.total_tokens == 15

    second = client.post(url)
    assert second.status_code == 200
    assert second.json()["chat"]["ok"] is False
    assert second.json()["chat"]["error"]["code"] == "monthly_limit_reached"
    assert len(provider.chat_requests()) == 1


def test_unknown_model_cost_is_recorded_as_unknown(app_factory, db_session):
    provider = ScriptedProvider()
    app = _app(app_factory, provider)
    client = new_client(app)
    user = register_user(client)
    profile = _create(client).json()
    assert client.post(f"/api/v1/ai/profiles/{profile['id']}/test").status_code == 200
    db_session.expire_all()
    run = db_session.execute(
        select(AiRun).where(AiRun.owner_id == uuid.UUID(user.id), AiRun.kind == "test")
    ).scalar_one()
    assert run.cost_known is False
    assert run.estimated_cost_usd is None
    assert run.total_tokens == 15
