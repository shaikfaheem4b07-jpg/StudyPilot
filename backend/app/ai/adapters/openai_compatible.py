"""OpenAI-compatible adapter: OpenAI, OpenRouter, Groq, Together, Mistral,
DeepSeek, Fireworks, Perplexity, Ollama, LM Studio, vLLM and other /v1 endpoints.

The API key travels only in the Authorization header, never in the URL or body.
"""
from __future__ import annotations

from typing import Iterator

from app.ai.adapters.base import AdapterBase
from app.ai.errors import ProviderUnavailable
from app.ai.registry import register
from app.ai.types import Capabilities, ChatDelta, ChatRequest, ChatResult, ProviderConfig, Usage


def _as_int(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def parse_usage(data) -> Usage | None:
    if not isinstance(data, dict):
        return None
    prompt = _as_int(data.get("prompt_tokens"))
    completion = _as_int(data.get("completion_tokens"))
    total = _as_int(data.get("total_tokens"))
    if prompt is None and completion is None and total is None:
        return None
    return Usage(prompt, completion, total).normalised()


def _unreadable() -> ProviderUnavailable:
    return ProviderUnavailable("The AI provider returned an unreadable response.", retryable=False)


@register
class OpenAICompatibleAdapter(AdapterBase):
    name = "openai_compatible"
    label = "OpenAI-compatible (OpenAI, OpenRouter, Groq, Ollama, ...)"
    supports_chat = True
    supports_embeddings = True
    uses_key = True
    key_required = False
    requires_base_url = True
    presets = [
        {"label": "OpenAI", "base_url": "https://api.openai.com/v1"},
        {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1"},
        {"label": "Groq", "base_url": "https://api.groq.com/openai/v1"},
        {"label": "Together", "base_url": "https://api.together.xyz/v1"},
        {"label": "Mistral", "base_url": "https://api.mistral.ai/v1"},
        {"label": "DeepSeek", "base_url": "https://api.deepseek.com/v1"},
        {"label": "Ollama (local)", "base_url": "http://localhost:11434/v1"},
        {"label": "LM Studio (local)", "base_url": "http://localhost:1234/v1"},
    ]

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
        headers = {"Content-Type": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        return headers

    def _url(self, cfg: ProviderConfig, path: str) -> str:
        return f"{self._base_url(cfg)}{path}"

    def _chat_body(self, cfg: ProviderConfig, request: ChatRequest, *, stream: bool) -> dict:
        body: dict = {
            "model": request.model or cfg.chat_model,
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
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                self._url(cfg, "/chat/completions"),
                headers=self._headers(cfg),
                json_body=self._chat_body(cfg, request, stream=False),
            )
        data = self._parse_json(response)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise _unreadable() from exc
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        if not isinstance(content, str):
            raise _unreadable()
        return ChatResult(text=content, usage=parse_usage(data.get("usage")), model=data.get("model"))

    def stream(self, cfg: ProviderConfig, request: ChatRequest) -> Iterator[ChatDelta]:
        with self._client() as client:
            for event in self._stream_json(
                client,
                "POST",
                self._url(cfg, "/chat/completions"),
                headers=self._headers(cfg),
                json_body=self._chat_body(cfg, request, stream=True),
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
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                self._url(cfg, "/embeddings"),
                headers=self._headers(cfg),
                json_body={"model": cfg.embedding_model, "input": list(texts)},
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

    def list_models(self, cfg: ProviderConfig) -> list[str] | None:
        from app.ai.errors import ProviderBadRequest

        with self._client() as client:
            try:
                response = self._send(client, "GET", self._url(cfg, "/models"), headers=self._headers(cfg))
            except ProviderBadRequest:
                # Some compatible servers do not expose /models.
                return None
        data = self._parse_json(response)
        items = data.get("data")
        if not isinstance(items, list):
            return None
        return sorted({str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")})
