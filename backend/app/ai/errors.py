"""Normalised provider errors.

User-facing messages never contain API keys, request bodies or raw upstream
payloads. Adapters map HTTP/driver failures to these classes.
"""
from __future__ import annotations


class ProviderError(Exception):
    code = "provider_error"
    default_message = "The AI provider request failed."
    retryable = False

    def __init__(
        self,
        user_message: str | None = None,
        *,
        retry_after: int | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.user_message = user_message or self.default_message
        self.retry_after = retry_after
        if retryable is not None:
            self.retryable = retryable
        super().__init__(self.user_message)


class ProviderAuthError(ProviderError):
    code = "provider_auth"
    default_message = "The AI provider rejected the API key. Check the key in your AI provider settings."
    retryable = False


class ProviderRateLimited(ProviderError):
    code = "provider_rate_limited"
    default_message = "The AI provider is rate limiting requests. Wait a moment and try again."


class ProviderUnavailable(ProviderError):
    code = "provider_unavailable"
    default_message = "The AI provider is unavailable right now. Try again later."
    retryable = True


class ProviderBadRequest(ProviderError):
    code = "provider_bad_request"
    default_message = "The AI provider rejected the request."
    retryable = False


class ContextTooLong(ProviderError):
    code = "context_too_long"
    default_message = "The prompt is too long for this model's context window."
    retryable = False


class ProviderInvalidOutput(ProviderError):
    code = "provider_invalid_output"
    default_message = "The AI provider returned output that did not match the expected format."
    retryable = False


class ProviderConfigurationError(ProviderError):
    code = "provider_config_error"
    default_message = "The AI provider settings are incomplete."
    retryable = False
