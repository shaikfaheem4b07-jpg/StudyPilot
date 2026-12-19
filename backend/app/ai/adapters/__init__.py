"""Importing this package registers every built-in adapter.

To add an adapter: create one module with an AdapterBase subclass decorated by
@register and import it here. That is the one file plus one line.
"""
from app.ai.adapters import (  # noqa: F401
    anthropic,
    azure_openai,
    base,
    gemini,
    local_embeddings,
    openai_compatible,
)
