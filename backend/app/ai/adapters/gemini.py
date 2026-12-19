"""Google Gemini adapter. The key travels in x-goog-api-key, never in the URL."""
from __future__ import annotations

from typing import Iterator

from app.ai.adapters.base import AdapterBase
from app.ai.errors import ProviderBadRequest, ProviderUnavailable
from app.ai.registry import register
from app.ai.types import Capabilities, ChatDelta, ChatRequest, ChatResult, ProviderConfig, Usage


def _unreadable() -> ProviderUnavailable:
    return ProviderUnavailable("The AI provider returned an unreadable response.", retryable=False)


def _usage(data: dict) -> Usage | None:
    meta = data.get("usageMetadata")
    if not isinstance(meta, dict):
        return None
    prompt = meta.get("promptTokenCount")
    completion = meta.get("candidatesTokenCount")
    total = meta.get("totalTokenCount")
    if prompt is None and completion is None and total is None:
        return None
    return Usage(prompt, completion, total).normalised()


def _text(data: dict) -> str:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ProviderBadRequest("The AI provider could not answer this request.")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts = [part.get("text", "") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)]
    return "".join(texts)


@register
class GeminiAdapter(AdapterBase):
    name = "gemini"
    label = "Google Gemini"
    supports_chat = True
    supports_embeddings = True
    uses_key = True
    key_required = True
    requires_base_url = False
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    def capabilities(self, cfg: ProviderConfig, model: str | None = None) -> Capabilities:
        extra = cfg.extra or {}
        return Capabilities(
            streaming=True,
            json_mode=True,
            tool_calls=True,
            vision=True,
            max_context=int(extra.get("max_context", 1000000)),
            max_output=int(extra.get("max_output", 8192)),
        )

    def _headers(self, cfg: ProviderConfig) -> dict[str, str]:
        return {"x-goog-api-key": cfg.api_key or "", "content-type": "application/json"}

    def _model(self, model: str | None) -> str:
        value = (model or "").strip()
        return value[len("models/") :] if value.startswith("models/") else value

    def _body(self, cfg: ProviderConfig, request: ChatRequest) -> dict:
        system_parts = [m.content for m in request.messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]
        generation: dict = {"temperature": request.temperature}
        if request.max_output_tokens:
            generation["maxOutputTokens"] = request.max_output_tokens
        if request.json_mode:
            generation["responseMimeType"] = "application/json"
        body: dict = {"contents": contents, "generationConfig": generation}
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return body

    def complete(self, cfg: ProviderConfig, request: ChatRequest) -> ChatResult:
        model = self._model(request.model or cfg.chat_model)
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                f"{self._base_url(cfg)}/models/{model}:generateContent",
                headers=self._headers(cfg),
                json_body=self._body(cfg, request),
            )
        data = self._parse_json(response)
        return ChatResult(text=_text(data), usage=_usage(data), model=model)

    def stream(self, cfg: ProviderConfig, request: ChatRequest) -> Iterator[ChatDelta]:
        model = self._model(request.model or cfg.chat_model)
        with self._client() as client:
            for event in self._stream_json(
                client,
                "POST",
                f"{self._base_url(cfg)}/models/{model}:streamGenerateContent",
                headers=self._headers(cfg),
                json_body=self._body(cfg, request),
                params={"alt": "sse"},
            ):
                usage = _usage(event)
                text = ""
                try:
                    text = _text(event)
                except ProviderBadRequest:
                    if usage is None:
                        raise
                if text or usage is not None:
                    yield ChatDelta(text=text, usage=usage)

    def embed(self, cfg: ProviderConfig, texts: list[str], kind: str = "document") -> list[list[float]]:
        if not texts:
            return []
        model = self._model(cfg.embedding_model)
        body = {
            "requests": [
                {"model": f"models/{model}", "content": {"parts": [{"text": text}]}}
                for text in texts
            ]
        }
        with self._client() as client:
            response = self._send(
                client,
                "POST",
                f"{self._base_url(cfg)}/models/{model}:batchEmbedContents",
                headers=self._headers(cfg),
                json_body=body,
            )
        data = self._parse_json(response)
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise _unreadable()
        try:
            return [[float(x) for x in item["values"]] for item in embeddings]
        except (KeyError, TypeError, ValueError) as exc:
            raise _unreadable() from exc

    def list_models(self, cfg: ProviderConfig) -> list[str] | None:
        from app.ai.errors import ProviderBadRequest

        with self._client() as client:
            try:
                response = self._send(
                    client,
                    "GET",
                    f"{self._base_url(cfg)}/models",
                    headers=self._headers(cfg),
                    params={"pageSize": 1000},
                )
            except ProviderBadRequest:
                return None
        data = self._parse_json(response)
        items = data.get("models")
        if not isinstance(items, list):
            return None
        names = []
        for item in items:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            name = str(item["name"])
            names.append(name[len("models/") :] if name.startswith("models/") else name)
        return sorted(set(names))
