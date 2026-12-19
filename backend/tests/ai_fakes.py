"""Scripted OpenAI-compatible provider for API-level tests (httpx.MockTransport)."""
from __future__ import annotations

import json

import httpx

from app.rag.embeddings import embed_text


class ScriptedProvider:
    """Emulates /chat/completions (stream + non-stream), /embeddings and /models.

    `chat_replies` is a queue of per-call overrides:
        {"text": str} or {"stream_parts": [str, ...]} or
        {"status": 401, "body": "...", "headers": {...}}
    When the queue is empty the defaults are used.
    """

    def __init__(
        self,
        *,
        chat_text: str = "Hello from the provider.",
        stream_parts: tuple[str, ...] = ("Hello ", "from the provider."),
        usage: tuple[int, int] | None = (10, 5),
        embedding_dim: int = 768,
        models: tuple[str, ...] = ("model-a", "model-b"),
        supports_models: bool = True,
    ) -> None:
        self.chat_text = chat_text
        self.stream_parts = list(stream_parts)
        self.usage = usage
        self.embedding_dim = embedding_dim
        self.models = list(models)
        self.supports_models = supports_models
        self.chat_replies: list[dict] = []
        self.embed_status: int = 200
        self.embed_replies: list[dict] = []
        self.models_status: int = 200
        self.requests: list[dict] = []
        self.transport = httpx.MockTransport(self.handle)

    # ---- helpers for assertions ----

    def chat_requests(self) -> list[dict]:
        return [r for r in self.requests if r["path"].endswith("/chat/completions")]

    def stream_requests(self) -> list[dict]:
        return [r for r in self.chat_requests() if (r["body"] or {}).get("stream") is True]

    def embedding_requests(self) -> list[dict]:
        return [r for r in self.requests if r["path"].endswith("/embeddings")]

    def _vector(self, text: str) -> list[float]:
        base = embed_text(text)
        if self.embedding_dim <= len(base):
            return (base + [0.0] * self.embedding_dim)[: self.embedding_dim]
        return base + [0.0] * (self.embedding_dim - len(base))

    # ---- transport ----

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = None
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = None
        record = {
            "method": request.method,
            "url": str(request.url),
            "path": request.url.path,
            "query": request.url.query.decode(),
            "headers": {k.lower(): v for k, v in request.headers.items()},
            "body": body,
            "raw": request.content,
        }
        self.requests.append(record)
        path = request.url.path

        if path.endswith("/chat/completions"):
            reply = self.chat_replies.pop(0) if self.chat_replies else {}
            status = int(reply.get("status", 200))
            if status >= 300:
                return httpx.Response(
                    status,
                    headers=reply.get("headers", {}),
                    text=reply.get("body", "provider error"),
                )
            usage = reply.get("usage", self.usage)
            if body and body.get("stream"):
                parts = reply.get("stream_parts", self.stream_parts)
                lines = [{"choices": [{"delta": {"content": part}}]} for part in parts]
                if usage is not None:
                    lines.append(
                        {"choices": [], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
                    )
                data = "".join(f"data: {json.dumps(line)}\n\n" for line in lines) + "data: [DONE]\n\n"
                return httpx.Response(200, content=data.encode("utf-8"), headers={"content-type": "text/event-stream"})
            payload = {"choices": [{"message": {"content": reply.get("text", self.chat_text)}}]}
            if usage is not None:
                payload["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1]}
            return httpx.Response(200, json=payload)

        if path.endswith("/embeddings"):
            if self.embed_replies:
                reply = self.embed_replies.pop(0)
                status = int(reply.get("status", self.embed_status))
                if status >= 300:
                    return httpx.Response(status, headers=reply.get("headers", {}), text=reply.get("body", "embed error"))
            elif self.embed_status >= 300:
                return httpx.Response(self.embed_status, text="embed error")
            inputs = list((body or {}).get("input") or [])
            vectors = [self._vector(text) for text in inputs]
            return httpx.Response(
                200, json={"data": [{"index": i, "embedding": vec} for i, vec in enumerate(vectors)]}
            )

        if path.endswith("/models"):
            if not self.supports_models or self.models_status >= 300:
                return httpx.Response(self.models_status if self.models_status >= 300 else 404, text="no models")
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})

        return httpx.Response(404, text="unknown path")
