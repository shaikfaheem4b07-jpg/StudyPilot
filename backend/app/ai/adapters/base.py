"""Base class and HTTP/SSE helpers shared by adapters."""
from __future__ import annotations

import json
from typing import Iterator

import httpx

from app.ai.errors import (
    ContextTooLong,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderError,
    ProviderRateLimited,
    ProviderUnavailable,
)
from app.ai.types import Capabilities, ChatDelta, ChatRequest, ChatResult, ProviderConfig
from app.config import Settings

_RETRY_AFTER_FIELDS = ("retry-after", "retry-after-ms")


def _retry_after_seconds(headers: httpx.Headers) -> int | None:
    raw = headers.get("retry-after")
    if raw:
        try:
            return max(0, int(float(raw)))
        except ValueError:
            return None
    raw_ms = headers.get("retry-after-ms")
    if raw_ms:
        try:
            return max(0, int(float(raw_ms) / 1000))
        except ValueError:
            return None
    return None


def _looks_like_context_error(body: str) -> bool:
    text = body.lower()
    needles = (
        "context length",
        "context window",
        "maximum context",
        "max context",
        "too many tokens",
        "token limit",
        "prompt is too long",
        "input is too long",
        "too long",
        "exceeds the maximum",
    )
    return any(needle in text for needle in needles)


def map_http_error(
    status: int,
    headers: httpx.Headers,
    body: str = "",
    *,
    auth_statuses: tuple[int, ...] = (401, 403),
    auth_hint: bool = False,
    rate_limit_statuses: tuple[int, ...] = (429,),
    overload_statuses: tuple[int, ...] = (529,),
) -> ProviderError:
    """Map an upstream HTTP failure to a safe, normalised error.

    The raw body is used only to classify the error; it is never placed in the
    message shown to users.
    """
    if body and ("api key not valid" in body.lower() or "api_key_invalid" in body.lower() or "incorrect api key" in body.lower()):
        auth_hint = True
    if status in auth_statuses or auth_hint:
        return ProviderAuthError()
    if status in rate_limit_statuses:
        return ProviderRateLimited(retry_after=_retry_after_seconds(headers))
    if status in overload_statuses or status >= 500 or status == 408:
        return ProviderUnavailable()
    if status == 400 or status == 404 or status == 422:
        if _looks_like_context_error(body):
            return ContextTooLong()
        return ProviderBadRequest()
    if 300 <= status < 400:
        return ProviderBadRequest("The AI provider returned an unexpected redirect.")
    return ProviderBadRequest()


class AdapterBase:
    """Every adapter implements the same method surface.

    Chat and embedding capabilities are declared with class attributes, so the
    registry and the API can describe an adapter without calling it.
    """

    name: str = ""
    label: str = ""
    supports_chat: bool = False
    supports_embeddings: bool = False
    uses_key: bool = True
    key_required: bool = False
    requires_base_url: bool = False
    default_base_url: str | None = None
    presets: list[dict] = []

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    # ---- helpers ----

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(self.settings.ai_request_timeout_seconds),
            follow_redirects=False,
            transport=self.transport,
            headers={"User-Agent": "StudyPilot-AI/0.1"},
        )

    def _base_url(self, cfg: ProviderConfig) -> str:
        base = cfg.base_url or self.default_base_url
        if not base:
            raise ProviderBadRequest("This provider needs a base URL.")
        return base.rstrip("/")

    def _send(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict | None = None,
        params: dict | None = None,
    ) -> httpx.Response:
        try:
            response = client.request(method, url, headers=headers, json=json_body, params=params)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(
                "The AI provider timed out. Try again.", retryable=True
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(retryable=True) from exc
        if response.status_code >= 300:
            raise map_http_error(response.status_code, response.headers, response.text)
        return response

    def _parse_json(self, response: httpx.Response) -> dict:
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderUnavailable(
                "The AI provider returned an unreadable response.", retryable=False
            ) from exc
        if not isinstance(data, dict):
            raise ProviderUnavailable(
                "The AI provider returned an unreadable response.", retryable=False
            )
        return data

    def _stream_json(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict | None = None,
        params: dict | None = None,
    ) -> Iterator[dict]:
        """POST and yield each parsed SSE `data:` JSON object. Stops at [DONE]."""
        try:
            with client.stream(method, url, headers=headers, json=json_body, params=params) as response:
                if response.status_code >= 300:
                    body = response.read().decode("utf-8", errors="replace")
                    raise map_http_error(response.status_code, response.headers, body)
                for line in response.iter_lines():
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    payload = line[len("data:") :].strip()
                    if not payload:
                        continue
                    if payload == "[DONE]":
                        break
                    try:
                        parsed = json.loads(payload)
                    except ValueError as exc:
                        raise ProviderUnavailable(
                            "The AI provider returned an unreadable response.", retryable=False
                        ) from exc
                    if isinstance(parsed, dict):
                        if isinstance(parsed.get("error"), dict):
                            raise self._stream_error(parsed["error"])
                        yield parsed
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable("The AI provider timed out. Try again.", retryable=True) from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(retryable=True) from exc

    def _stream_error(self, error: dict) -> ProviderError:
        err_type = str(error.get("type") or error.get("status") or "").lower()
        message = str(error.get("message") or "")
        if "auth" in err_type or "permission" in err_type:
            return ProviderAuthError()
        if "rate" in err_type or "quota" in err_type:
            return ProviderRateLimited()
        if "overloaded" in err_type or "unavailable" in err_type:
            return ProviderUnavailable()
        if _looks_like_context_error(message):
            return ContextTooLong()
        return ProviderBadRequest()

    # ---- adapter surface (overridden by subclasses) ----

    def capabilities(self, cfg: ProviderConfig, model: str | None = None) -> Capabilities:
        if not (self.supports_chat or self.supports_embeddings):
            raise ProviderBadRequest("This provider is not available.")
        raise ProviderBadRequest("This provider does not support this operation.")

    def complete(self, cfg: ProviderConfig, request: ChatRequest) -> ChatResult:
        raise ProviderBadRequest("This provider does not support chat completions.")

    def stream(self, cfg: ProviderConfig, request: ChatRequest) -> Iterator[ChatDelta]:
        result = self.complete(cfg, request)
        yield ChatDelta(text=result.text, usage=result.usage)

    def embed(self, cfg: ProviderConfig, texts: list[str], kind: str = "document") -> list[list[float]]:
        raise ProviderBadRequest("This provider does not offer embeddings. Choose a separate embedding profile.")

    def list_models(self, cfg: ProviderConfig) -> list[str] | None:
        """Return model ids, or None when the provider has no list endpoint."""
        return None
