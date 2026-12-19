"""Offline embeddings through sentence-transformers (optional dependency).

If the package or the model is not installed on the server, the adapter fails
with a clear message instead of pretending an embedding exists.
"""
from __future__ import annotations

import threading

from app.ai.adapters.base import AdapterBase
from app.ai.errors import ProviderBadRequest, ProviderUnavailable
from app.ai.registry import register
from app.ai.types import Capabilities, ProviderConfig

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

_MODEL_CACHE: dict[str, object] = {}
_LOCK = threading.Lock()


@register
class LocalEmbeddingsAdapter(AdapterBase):
    name = "local_embeddings"
    label = "Local embeddings (sentence-transformers)"
    supports_chat = False
    supports_embeddings = True
    uses_key = False
    key_required = False
    requires_base_url = False
    default_base_url = None

    def capabilities(self, cfg: ProviderConfig, model: str | None = None) -> Capabilities:
        raise ProviderBadRequest("This provider only creates embeddings.")

    def _get_model(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except Exception as exc:
            raise ProviderUnavailable(
                "Local embedding models are not installed on this server.",
                retryable=False,
            ) from exc
        with _LOCK:
            if model_name not in _MODEL_CACHE:
                try:
                    _MODEL_CACHE[model_name] = SentenceTransformer(model_name)
                except Exception as exc:
                    raise ProviderUnavailable(
                        "The local embedding model could not be loaded.",
                        retryable=False,
                    ) from exc
            return _MODEL_CACHE[model_name]

    def embed(self, cfg: ProviderConfig, texts: list[str], kind: str = "document") -> list[list[float]]:
        model_name = cfg.embedding_model or DEFAULT_MODEL
        model = self._get_model(model_name)
        try:
            vectors = model.encode(list(texts), normalize_embeddings=True)
        except Exception as exc:
            raise ProviderUnavailable(
                "The local embedding model failed to run.", retryable=False
            ) from exc
        return [[float(x) for x in vector] for vector in vectors]
