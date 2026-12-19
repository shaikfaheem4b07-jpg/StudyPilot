"""Anthropic Claude adapter (Messages API). Anthropic has no embeddings API."""
from __future__ import annotations

from typing import Iterator

from app.ai.adapters.base import AdapterBase
from app.ai.errors import ProviderUnavailable
from app.ai.registry import register
from app.ai.types import Capabilities, ChatDelta, ChatRequest, ChatResult, ProviderConfig, Usage


def _unreadable() -> ProviderUnavailable:
    return ProviderUnavailable("The AI provider returned an unreadable response.", retryable=False)


@register
class AnthropicAdapter(AdapterBase):
    name = "anthropic"
    label = "Anthropic Claude"
    supports_chat = True
    supports_embeddings = False
    uses_key = True
    key_required = True
    requires_base_url = False
    default_base_url = "https://api.anthropic.com"

    def capabilities(self, cfg: ProviderConfig, model: str | None = None) -> Capabilities:
        extra = cfg.extra or {}
        return Capabilities(
            streaming=True,
            json_mode=False,
            tool_calls=True,
            vision=True,
            max_context=int(extra.get("max_context", 200000)),
            max_output=int(extra.get("max_output", 8192)),
        )

    def _headers(self, cfg: ProviderConfig) -> dict[str, str]:
        version = str((cfg.extra or {}).get("anthropic_version", "2023-06-01"))
        return {
            "x-api-key": cfg.api_key or "",
            "anthropic-version": version,
            "content-type": "application/json",
        }

    def _body(self, cfg: ProviderConfig, request: ChatRequest, *, stream: bool) -> dict:
        system_parts = [m.content for m in request.messages if m.role == "system"]
        messages = [
            {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
            for m in request.messages
            if m.role != "system"
        ]
        body: dict = {
            "model": request.model or cfg.chat_model,
            "max_tokens": request.max_output_tokens or 1024,
            "temperature": request.temperature,
            "messages": messages,
        }
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        if stream:
            body["stream"] = True
        return body

    def complete(self, cfg: ProviderConfig, request: ChatRequest) -> ChatResult:
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                f"{self._base_url(cfg)}/v1/messages",
                headers=self._headers(cfg),
                json_body=self._body(cfg, request, stream=False),
            )
        data = self._parse_json(response)
        content = data.get("content")
        if not isinstance(content, list):
            raise _unreadable()
        text = "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
        )
        usage_data = data.get("usage") or {}
        usage = None
        if "input_tokens" in usage_data or "output_tokens" in usage_data:
            usage = Usage(
                prompt_tokens=usage_data.get("input_tokens"),
                completion_tokens=usage_data.get("output_tokens"),
            ).normalised()
        return ChatResult(text=text, usage=usage, model=data.get("model"))

    def stream(self, cfg: ProviderConfig, request: ChatRequest) -> Iterator[ChatDelta]:
        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        with self._client() as client:
            for event in self._stream_json(
                client,
                "POST",
                f"{self._base_url(cfg)}/v1/messages",
                headers=self._headers(cfg),
                json_body=self._body(cfg, request, stream=True),
            ):
                event_type = event.get("type")
                if event_type == "message_start":
                    usage = (event.get("message") or {}).get("usage") or {}
                    prompt_tokens = usage.get("input_tokens", prompt_tokens)
                elif event_type == "content_block_delta":
                    text = (event.get("delta") or {}).get("text")
                    if isinstance(text, str) and text:
                        yield ChatDelta(text=text)
                elif event_type == "message_delta":
                    usage = event.get("usage") or {}
                    completion_tokens = usage.get("output_tokens", completion_tokens)
                    yield ChatDelta(
                        text="",
                        usage=Usage(prompt_tokens, completion_tokens).normalised(),
                    )

    def list_models(self, cfg: ProviderConfig) -> list[str] | None:
        from app.ai.errors import ProviderBadRequest

        with self._client() as client:
            try:
                response = self._send(
                    client,
                    "GET",
                    f"{self._base_url(cfg)}/v1/models",
                    headers=self._headers(cfg),
                    params={"limit": 1000},
                )
            except ProviderBadRequest:
                return None
        data = self._parse_json(response)
        items = data.get("data")
        if not isinstance(items, list):
            return None
        return sorted({str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")})
