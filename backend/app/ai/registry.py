"""Adapter registry: adding an adapter is one file plus one @register line."""
from __future__ import annotations

import httpx

from app.ai.errors import ProviderBadRequest
from app.config import Settings

_CLASSES: dict[str, type] = {}

BUILTINS: dict[str, dict] = {
    "local_extractive": {
        "name": "local_extractive",
        "label": "Extractive mode (no AI provider)",
        "supports_chat": True,
        "supports_embeddings": False,
        "uses_key": False,
        "key_required": False,
        "requires_base_url": False,
        "default_base_url": None,
        "presets": [],
        "builtin": True,
    }
}


def register(cls):
    if not getattr(cls, "name", ""):
        raise ValueError("Adapter class needs a name")
    _CLASSES[cls.name] = cls
    return cls


def adapter_class(name: str):
    return _CLASSES.get(name)


def create_adapter(name: str, settings: Settings, transport: httpx.BaseTransport | None = None):
    cls = _CLASSES.get(name)
    if cls is None:
        raise ProviderBadRequest("Unknown AI provider adapter.")
    return cls(settings, transport=transport)


def adapter_info() -> list[dict]:
    infos = [dict(info) for info in BUILTINS.values()]
    for cls in sorted(_CLASSES.values(), key=lambda c: c.name):
        infos.append(
            {
                "name": cls.name,
                "label": cls.label,
                "supports_chat": cls.supports_chat,
                "supports_embeddings": cls.supports_embeddings,
                "uses_key": cls.uses_key,
                "key_required": cls.key_required,
                "requires_base_url": cls.requires_base_url,
                "default_base_url": cls.default_base_url,
                "presets": cls.presets,
                "builtin": False,
            }
        )
    return infos
