"""Shared request/response types for chat and embedding adapters."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Capabilities:
    streaming: bool = True
    json_mode: bool = False
    tool_calls: bool = False
    vision: bool = False
    max_context: int = 8192
    max_output: int = 2048

    def as_dict(self) -> dict:
        return {
            "streaming": self.streaming,
            "json_mode": self.json_mode,
            "tool_calls": self.tool_calls,
            "vision": self.vision,
            "max_context": self.max_context,
            "max_output": self.max_output,
        }


@dataclass
class ChatMessage:
    role: str  # system | user | assistant
    content: str


@dataclass
class ChatRequest:
    model: str
    messages: list[ChatMessage]
    temperature: float = 0.2
    max_output_tokens: int | None = None
    json_mode: bool = False


@dataclass
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

    def normalised(self) -> "Usage":
        total = self.total_tokens
        if total is None and self.prompt_tokens is not None and self.completion_tokens is not None:
            total = self.prompt_tokens + self.completion_tokens
        return Usage(self.prompt_tokens, self.completion_tokens, total)


@dataclass
class ChatDelta:
    text: str = ""
    usage: Usage | None = None


@dataclass
class ChatResult:
    text: str
    usage: Usage | None = None
    model: str | None = None


@dataclass
class ProviderConfig:
    """Resolved provider settings with the decrypted key kept only in memory."""

    adapter: str
    base_url: str | None = None
    chat_model: str | None = None
    embedding_model: str | None = None
    embedding_dim: int | None = None
    api_key: str | None = None
    extra: dict = field(default_factory=dict)
    profile_id: str | None = None
    label: str | None = None
    source: str = "profile"

    def __repr__(self) -> str:  # never expose api_key in logs or tracebacks
        return (
            f"ProviderConfig(adapter={self.adapter!r}, base_url={self.base_url!r}, "
            f"chat_model={self.chat_model!r}, embedding_model={self.embedding_model!r}, "
            f"profile_id={self.profile_id!r}, source={self.source!r}, api_key={'***' if self.api_key else None})"
        )
