"""Azure OpenAI adapter: deployment URLs, api-version query parameter, api-key header."""
from __future__ import annotations

from typing import Iterator
from urllib.parse import quote

from app.ai.adapters.base import AdapterBase
from app.ai.adapters.openai_compatible import parse_usage
from app.ai.errors import ProviderUnavailable
from app.ai.registry import register
from app.ai.types import Capabilities, ChatDelta, ChatRequest, ChatResult, ProviderConfig


def _unreadable() -> ProviderUnavailable:
    return ProviderUnavailable("The AI provider returned an unreadable response.", retryable=False)


@register
class AzureOpenAIAdapter(AdapterBase):
    name = "azure_openai"
    label = "Azure OpenAI"
    supports_chat = True
    supports_embeddings = True
    uses_key = True
    key_required = True
    requires_base_url = True
    default_base_url = None

    def capabilities(self, cfg: ProviderConfig, model: str | None = None) -> Capabilities:
        extra = cfg.extra or {}
        return Capabilities(
            streaming=True,
            json_mode=True,
            tool_calls=False,
            vision=bool(extra.get("vision", False)),
            max_context=int(extra.get("max_context", 128000)),
            max_output=int(extra.get("max_output", 4096)),
        )

    def _headers(self, cfg: ProviderConfig) -> dict[str, str]:
        return {"api-key": cfg.api_key or "", "Content-Type": "application/json"}

    def _params(self, cfg: ProviderConfig) -> dict[str, str]:
        return {"api-version": str((cfg.extra or {}).get("api_version", "2024-10-21"))}

    def _deployment_url(self, cfg: ProviderConfig, deployment: str, path: str) -> str:
        return f"{self._base_url(cfg)}/openai/deployments/{quote(deployment, safe='')}/{path}"

    def _chat_body(self, cfg: ProviderConfig, request: ChatRequest, *, stream: bool) -> dict:
        body: dict = {
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
        }
        if request.max_output_tokens:
            body["max_tokens"] = request.max_output_tokens
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}
        if stream:
            body["stream"] = True
        return body

    def complete(self, cfg: ProviderConfig, request: ChatRequest) -> ChatResult:
        deployment = request.model or cfg.chat_model or ""
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                self._deployment_url(cfg, deployment, "chat/completions"),
                headers=self._headers(cfg),
                json_body=self._chat_body(cfg, request, stream=False),
                params=self._params(cfg),
            )
        data = self._parse_json(response)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise _unreadable() from exc
        if not isinstance(content, str):
            raise _unreadable()
        return ChatResult(text=content, usage=parse_usage(data.get("usage")), model=deployment)

    def stream(self, cfg: ProviderConfig, request: ChatRequest) -> Iterator[ChatDelta]:
        deployment = request.model or cfg.chat_model or ""
        with self._client() as client:
            for event in self._stream_json(
                client,
                "POST",
                self._deployment_url(cfg, deployment, "chat/completions"),
                headers=self._headers(cfg),
                json_body=self._chat_body(cfg, request, stream=True),
                params=self._params(cfg),
            ):
                usage = parse_usage(event.get("usage"))
                choices = event.get("choices")
                text = ""
                if isinstance(choices, list) and choices:
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str):
                        text = content
                if text or usage is not None:
                    yield ChatDelta(text=text, usage=usage)

    def embed(self, cfg: ProviderConfig, texts: list[str], kind: str = "document") -> list[list[float]]:
        if not texts:
            return []
        deployment = cfg.embedding_model or ""
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                self._deployment_url(cfg, deployment, "embeddings"),
                headers=self._headers(cfg),
                json_body={"input": list(texts)},
                params=self._params(cfg),
            )
        data = self._parse_json(response)
        try:
            items = sorted(data["data"], key=lambda item: item.get("index", 0))
            vectors = [[float(x) for x in item["embedding"]] for item in items]
        except (KeyError, TypeError, ValueError) as exc:
            raise _unreadable() from exc
        if len(vectors) != len(texts):
            raise _unreadable()
        return vectors
