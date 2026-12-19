"""Provider conformance tests: every HTTP adapter must behave the same way.

Uses httpx.MockTransport at the adapter boundary, so no network is touched.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.ai import registry
from app.ai.adapters.anthropic import AnthropicAdapter
from app.ai.adapters.azure_openai import AzureOpenAIAdapter
from app.ai.adapters.gemini import GeminiAdapter
from app.ai.adapters.local_embeddings import LocalEmbeddingsAdapter
from app.ai.adapters.openai_compatible import OpenAICompatibleAdapter
from app.ai.errors import (
    ContextTooLong,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderRateLimited,
    ProviderUnavailable,
)
from app.ai.types import ChatMessage, ChatRequest, ProviderConfig
from app.config import Settings

BASE = "https://93.184.216.34/v1"
KEY = "sk-conformance-secret-key-1234567890"
APP_ANTHROPIC = "https://93.184.216.34"
APP_GEMINI = "https://93.184.216.34/v1beta"
APP_AZURE = "https://93.184.216.34"


def _settings() -> Settings:
    return Settings(ai_retry_backoff_seconds=0.0, app_env="test")


def _openai_chat_body() -> dict:
    return {"choices": [{"message": {"content": "hello world"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 2}}


def _openai_stream_bytes() -> bytes:
    lines = [
        {"choices": [{"delta": {"content": "hel"}}]},
        {"choices": [{"delta": {"content": "lo"}}]},
        {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 3}},
    ]
    return "".join(f"data: {json.dumps(line)}\n\n" for line in lines).encode() + b"data: [DONE]\n\n"


def _anthropic_stream_bytes() -> bytes:
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 4}}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hel"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "lo"}},
        {"type": "message_delta", "usage": {"output_tokens": 3}},
    ]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode()


def _gemini_stream_bytes() -> bytes:
    events = [
        {"candidates": [{"content": {"parts": [{"text": "hel"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "lo"}]}}], "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 3}},
    ]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode()


def _sse(body: bytes) -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})


class AdapterSpec:
    name = ""
    base_url = ""
    chat_model = ""
    emb_model = ""
    embed_url = ""
    models_url = ""
    key_header = ""
    stream_is_different_url = False

    def cfg(self, api_key=KEY) -> ProviderConfig:
        return ProviderConfig(
            adapter=self.name,
            base_url=self.base_url,
            chat_model=self.chat_model,
            embedding_model=self.emb_model,
            api_key=api_key,
            extra=self.extra(),
        )

    def extra(self) -> dict:
        return {}

    def adapter(self, transport):
        raise NotImplementedError

    def handler(self):
        def handle(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/chat/completions"):
                if request.url.path.endswith(":streamGenerateContent") or False:
                    pass
                return httpx.Response(200, json=_openai_chat_body())
            if path.endswith("/messages"):
                return httpx.Response(
                    200,
                    json={
                        "content": [{"type": "text", "text": "hello world"}],
                        "usage": {"input_tokens": 5, "output_tokens": 2},
                        "model": self.chat_model,
                    },
                )
            if path.endswith(":generateContent"):
                return httpx.Response(
                    200,
                    json={
                        "candidates": [{"content": {"parts": [{"text": "hello world"}]}}],
                        "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "totalTokenCount": 7},
                    },
                )
            if path.endswith("/embeddings"):
                body = json.loads(request.content)
                return httpx.Response(
                    200, json={"data": [{"index": i, "embedding": [0.1, 0.2, 0.3, 0.4]} for i in range(len(body["input"]))]}
                )
            if path.endswith(":batchEmbedContents"):
                body = json.loads(request.content)
                return httpx.Response(
                    200, json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]} for _ in body["requests"]]}
                )
            if path.endswith("/models"):
                return httpx.Response(200, json=self.models_body())
            raise AssertionError(f"unexpected URL {request.url}")

        return handle

    def models_body(self) -> dict:
        raise NotImplementedError

    def stream_bytes(self) -> bytes:
        raise NotImplementedError


class OpenAISpec(AdapterSpec):
    name = "openai_compatible"
    base_url = BASE
    chat_model = "gpt-test"
    emb_model = "embed-test"
    embed_url = BASE + "/embeddings"
    models_url = BASE + "/models"
    key_header = "authorization"

    def adapter(self, transport):
        return OpenAICompatibleAdapter(_settings(), transport)

    def models_body(self):
        return {"data": [{"id": "b-model"}, {"id": "a-model"}]}

    def stream_bytes(self):
        return _openai_stream_bytes()

    def handler(self):
        base = super().handler()

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith(":streamGenerateContent"):
                raise AssertionError("unexpected gemini path")
            if request.url.path.endswith("/chat/completions") and json.loads(request.content).get("stream"):
                return _sse(self.stream_bytes())
            return base(request)

        return handle


class AnthropicSpec(AdapterSpec):
    name = "anthropic"
    base_url = APP_ANTHROPIC
    chat_model = "claude-test"
    emb_model = ""
    models_url = APP_ANTHROPIC + "/v1/models"
    key_header = "x-api-key"

    def adapter(self, transport):
        return AnthropicAdapter(_settings(), transport)

    def models_body(self):
        return {"data": [{"id": "claude-b"}, {"id": "claude-a"}]}

    def stream_bytes(self):
        return _anthropic_stream_bytes()

    def handler(self):
        base = super().handler()

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/messages") and json.loads(request.content).get("stream"):
                return _sse(self.stream_bytes())
            return base(request)

        return handle


class GeminiSpec(AdapterSpec):
    name = "gemini"
    base_url = APP_GEMINI
    chat_model = "gemini-test"
    emb_model = "text-embedding-test"
    embed_url = APP_GEMINI + "/models/text-embedding-test:batchEmbedContents"
    models_url = APP_GEMINI + "/models"
    key_header = "x-goog-api-key"
    stream_is_different_url = True

    def adapter(self, transport):
        return GeminiAdapter(_settings(), transport)

    def models_body(self):
        return {"models": [{"name": "models/gemini-b"}, {"name": "models/gemini-a"}]}

    def stream_bytes(self):
        return _gemini_stream_bytes()

    def handler(self):
        base = super().handler()

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith(":streamGenerateContent"):
                return _sse(self.stream_bytes())
            return base(request)

        return handle


class AzureSpec(AdapterSpec):
    name = "azure_openai"
    base_url = APP_AZURE
    chat_model = "azure-chat-deploy"
    emb_model = "azure-emb-deploy"
    embed_url = APP_AZURE + "/openai/deployments/azure-emb-deploy/embeddings"
    models_url = ""
    key_header = "api-key"

    def extra(self):
        return {"api_version": "2024-10-21"}

    def adapter(self, transport):
        return AzureOpenAIAdapter(_settings(), transport)

    def models_body(self):
        raise AssertionError("Azure adapter has no model list")

    def stream_bytes(self):
        return _openai_stream_bytes()

    def handler(self):
        base = super().handler()

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/chat/completions") and json.loads(request.content).get("stream"):
                return _sse(self.stream_bytes())
            return base(request)

        return handle


SPECS = [OpenAISpec(), AnthropicSpec(), GeminiSpec(), AzureSpec()]
SPEC_IDS = [spec.name for spec in SPECS]
EMBEDDING_SPECS = [spec for spec in SPECS if spec.emb_model]
CHAT_URL_PARTS = {
    "openai_compatible": "/chat/completions",
    "anthropic": "/v1/messages",
    "gemini": ":generateContent",
    "azure_openai": "/openai/deployments/azure-chat-deploy/chat/completions",
}


def _wrap(handler, calls: list[httpx.Request]) -> httpx.MockTransport:
    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    return httpx.MockTransport(wrapped)


def _assert_key_safe(calls: list[httpx.Request], key: str = KEY):
    for request in calls:
        assert key not in str(request.url)
        assert key.encode() not in request.content
        for value in request.headers.values():
            if key in value:
                break
        else:
            raise AssertionError(f"key missing from headers for {request.url}")


def _assert_no_key_anywhere(calls: list[httpx.Request], key: str = KEY):
    for request in calls:
        assert key not in str(request.url)
        assert key.encode() not in request.content


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_complete_request_shape_and_result(spec):
    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(spec.handler(), calls))
    cfg = spec.cfg()
    request = ChatRequest(
        model=spec.chat_model,
        messages=[ChatMessage("system", "be brief"), ChatMessage("user", "hi")],
        temperature=0.1,
    )
    result = adapter.complete(cfg, request)
    assert result.text == "hello world"
    assert result.usage is not None
    assert result.usage.prompt_tokens == 5
    assert result.usage.completion_tokens == 2
    assert result.usage.total_tokens == 7

    assert len(calls) == 1
    sent = calls[0]
    assert sent.method == "POST"
    assert CHAT_URL_PARTS[spec.name] in sent.url.path
    assert sent.headers[spec.key_header] == (f"Bearer {KEY}" if spec.key_header == "authorization" else KEY)
    body = json.loads(sent.content)
    assert "stream" not in body or body["stream"] is False
    _assert_key_safe(calls)
    if spec.name == "gemini":
        assert parse_qs(sent.url.query.decode()) == {} or "alt" not in str(sent.url)
        assert body["contents"][0]["role"] == "user"
        assert body["systemInstruction"]["parts"][0]["text"] == "be brief"
    elif spec.name == "anthropic":
        assert body["system"] == "be brief"
        assert [m["role"] for m in body["messages"]] == ["user"]
        assert body["max_tokens"] >= 1
    elif spec.name == "azure_openai":
        assert parse_qs(sent.url.query.decode())["api-version"] == ["2024-10-21"]
        assert "model" not in body
    else:
        assert body["model"] == spec.chat_model
        assert [m["role"] for m in body["messages"]] == ["system", "user"]


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_stream_parses_text_and_usage(spec):
    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(spec.handler(), calls))
    cfg = spec.cfg()
    request = ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")])
    deltas = list(adapter.stream(cfg, request))
    text = "".join(d.text for d in deltas)
    assert text == "hello"
    usages = [d.usage for d in deltas if d.usage is not None]
    assert usages, "stream must report token usage"
    assert usages[-1].completion_tokens == 3
    assert usages[-1].prompt_tokens is not None
    assert len(calls) == 1
    sent = calls[0]
    if spec.stream_is_different_url:
        assert ":streamGenerateContent" in sent.url.path
        assert parse_qs(sent.url.query.decode()).get("alt") == ["sse"]
    else:
        body = json.loads(sent.content)
        assert body["stream"] is True
        assert "model" not in body or body["model"] == spec.chat_model
    _assert_key_safe(calls)


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize(
    "status, headers, body, exc_cls, retry_after",
    [
        (401, {}, '{"error":"bad key"}', ProviderAuthError, None),
        (403, {}, "forbidden", ProviderAuthError, None),
        (429, {"retry-after": "7"}, "slow down", ProviderRateLimited, 7),
        (429, {"retry-after-ms": "1500"}, "slow down", ProviderRateLimited, 1),
        (500, {}, "boom", ProviderUnavailable, None),
        (503, {}, "down", ProviderUnavailable, None),
        (400, {}, "maximum context length exceeded", ContextTooLong, None),
        (400, {}, "context_length_exceeded: prompt is too long", ContextTooLong, None),
        (400, {}, "bad parameter", ProviderBadRequest, None),
        (422, {}, "unprocessable", ProviderBadRequest, None),
    ],
)
def test_error_normalisation(spec, status, headers, body, exc_cls, retry_after):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers=headers, text=body)

    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(handler, calls))
    request = ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")])
    with pytest.raises(exc_cls) as info:
        adapter.complete(spec.cfg(), request)
    exc = info.value
    assert KEY not in exc.user_message
    assert "bad parameter" not in exc.user_message or exc_cls is not ProviderAuthError
    if retry_after is not None:
        assert exc.retry_after == retry_after
    if exc_cls is ProviderUnavailable:
        assert exc.retryable is True
    else:
        assert exc.retryable is False
    assert len(calls) == 1


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_redirects_are_not_followed(spec):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://93.184.216.34/elsewhere"})

    adapter = spec.adapter(httpx.MockTransport(handler))
    with pytest.raises(ProviderBadRequest) as info:
        adapter.complete(spec.cfg(), ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")]))
    assert "redirect" in info.value.user_message.lower()
    assert len(calls) == 1


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_timeouts_and_network_errors_are_unavailable(spec):
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    adapter = spec.adapter(httpx.MockTransport(timeout_handler))
    with pytest.raises(ProviderUnavailable) as info:
        adapter.complete(spec.cfg(), ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")]))
    assert info.value.retryable is True
    assert "timed out" in info.value.user_message.lower()

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    adapter = spec.adapter(httpx.MockTransport(connect_handler))
    with pytest.raises(ProviderUnavailable) as info:
        adapter.complete(spec.cfg(), ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")]))
    assert info.value.retryable is True


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_stream_error_status_normalised(spec):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "3"}, text="rate limited")

    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(handler, calls))
    with pytest.raises(ProviderRateLimited) as info:
        list(adapter.stream(spec.cfg(), ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")])))
    assert info.value.retry_after == 3


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_capabilities(spec):
    adapter = spec.adapter(None)
    caps = adapter.capabilities(spec.cfg(), spec.chat_model)
    assert caps.streaming is True
    assert caps.max_context > 0 and caps.max_output > 0
    assert caps.json_mode is (spec.name in {"openai_compatible", "gemini", "azure_openai"})
    assert caps.vision is (spec.name in {"anthropic", "gemini"})
    assert caps.as_dict()["json_mode"] is caps.json_mode


@pytest.mark.parametrize("spec", EMBEDDING_SPECS, ids=[s.name for s in EMBEDDING_SPECS])
def test_embeddings(spec):
    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(spec.handler(), calls))
    vectors = adapter.embed(spec.cfg(), ["one", "two"])
    assert len(vectors) == 2
    assert all(len(v) == 4 for v in vectors)
    sent = calls[0]
    assert sent.method == "POST"
    assert spec.embed_url == str(sent.url).split("?")[0]
    if spec.name == "azure_openai":
        assert parse_qs(sent.url.query.decode())["api-version"] == ["2024-10-21"]
    _assert_key_safe(calls)
    # Empty input never calls the provider.
    assert adapter.embed(spec.cfg(), []) == []
    assert len(calls) == 1


def test_anthropic_has_no_embeddings():
    adapter = AnthropicAdapter(_settings(), None)
    with pytest.raises(ProviderBadRequest) as info:
        adapter.embed(AnthropicSpec().cfg(), ["one"])
    assert "embedding" in info.value.user_message.lower()


@pytest.mark.parametrize(
    "spec, expected",
    [
        (OpenAISpec(), ["a-model", "b-model"]),
        (AnthropicSpec(), ["claude-a", "claude-b"]),
        (GeminiSpec(), ["gemini-a", "gemini-b"]),
    ],
    ids=["openai_compatible", "anthropic", "gemini"],
)
def test_list_models_supported(spec, expected):
    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(spec.handler(), calls))
    models = adapter.list_models(spec.cfg())
    assert models == expected
    sent = calls[0]
    assert sent.method == "GET"
    assert spec.models_url == str(sent.url).split("?")[0]
    _assert_key_safe(calls)


def test_azure_has_no_model_list():
    assert AzureOpenAIAdapter(_settings(), None).list_models(AzureSpec().cfg()) is None


def test_openai_list_models_unsupported_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="no models endpoint")

    adapter = OpenAICompatibleAdapter(_settings(), httpx.MockTransport(handler))
    assert adapter.list_models(OpenAISpec().cfg()) is None


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_key_never_in_url_or_body_on_any_path(spec):
    calls: list[httpx.Request] = []
    adapter = spec.adapter(_wrap(spec.handler(), calls))
    cfg = spec.cfg()
    adapter.complete(cfg, ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")]))
    list(adapter.stream(cfg, ChatRequest(model=spec.chat_model, messages=[ChatMessage("user", "hi")])))
    if spec.emb_model:
        adapter.embed(cfg, ["a"])
    if spec.name != "azure_openai":
        adapter.list_models(cfg)
    assert len(calls) >= 3
    _assert_no_key_anywhere(calls)


def test_openai_compatible_works_without_key():
    calls: list[httpx.Request] = []
    adapter = OpenAISpec().adapter(_wrap(OpenAISpec().handler(), calls))
    cfg = OpenAISpec().cfg(api_key=None)
    result = adapter.complete(cfg, ChatRequest(model="local-model", messages=[ChatMessage("user", "hi")]))
    assert result.text == "hello world"
    assert "authorization" not in calls[0].headers


def test_openai_compatible_malformed_response_is_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    adapter = OpenAICompatibleAdapter(_settings(), httpx.MockTransport(handler))
    with pytest.raises(ProviderUnavailable) as info:
        adapter.complete(OpenAISpec().cfg(), ChatRequest(model="m", messages=[ChatMessage("user", "hi")]))
    assert info.value.retryable is False


# ---------- registry metadata ----------


def test_registry_lists_all_phase2_adapters():
    infos = {info["name"]: info for info in registry.adapter_info()}
    for name in ("local_extractive", "openai_compatible", "anthropic", "gemini", "azure_openai", "local_embeddings"):
        assert name in infos, name
    assert infos["local_extractive"]["builtin"] is True
    assert infos["local_extractive"]["supports_chat"] is True
    assert infos["local_extractive"]["supports_embeddings"] is False
    assert infos["anthropic"]["supports_chat"] is True and infos["anthropic"]["supports_embeddings"] is False
    assert infos["anthropic"]["key_required"] is True
    assert infos["local_embeddings"]["supports_chat"] is False
    assert infos["local_embeddings"]["supports_embeddings"] is True
    assert infos["local_embeddings"]["uses_key"] is False
    assert infos["openai_compatible"]["requires_base_url"] is True
    assert infos["openai_compatible"]["key_required"] is False
    assert infos["gemini"]["default_base_url"].startswith("https://")
    assert infos["openai_compatible"]["presets"]
    assert infos["local_extractive"]["presets"] == []


def test_registry_create_unknown_adapter_raises():
    with pytest.raises(ProviderBadRequest):
        registry.create_adapter("does_not_exist", _settings())


def test_registry_classes_expose_stable_names():
    assert OpenAICompatibleAdapter.name == "openai_compatible"
    assert AnthropicAdapter.name == "anthropic"
    assert GeminiAdapter.name == "gemini"
    assert AzureOpenAIAdapter.name == "azure_openai"
    assert LocalEmbeddingsAdapter.name == "local_embeddings"
    for cls in (OpenAICompatibleAdapter, AnthropicAdapter, GeminiAdapter, AzureOpenAIAdapter, LocalEmbeddingsAdapter):
        assert registry.adapter_class(cls.name) is cls


def test_provider_config_repr_masks_key():
    cfg = ProviderConfig(adapter="openai_compatible", api_key=KEY)
    text = repr(cfg)
    assert KEY not in text
    assert "***" in text


def test_adapter_labels_and_presets_are_public_metadata_only():
    for info in registry.adapter_info():
        assert "api_key" not in json.dumps(info).lower()
        assert "sk-" not in json.dumps(info)
        assert isinstance(info["label"], str) and info["label"]
