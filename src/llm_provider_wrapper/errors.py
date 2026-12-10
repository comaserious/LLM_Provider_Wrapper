"""Stable errors; native bodies and credentials never enter public messages."""

from typing import Any


class LLMError(Exception):
    def __init__(
        self,
        message: str = "Provider request failed",
        *,
        code: str | None = None,
        status_code: int | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.request_id = request_id
        self.retry_after = retry_after
        self.attempts: tuple[Any, ...] = ()


class AuthenticationError(LLMError):
    pass


class RateLimitError(LLMError):
    pass


class LLMTimeoutError(LLMError):
    pass


class LLMConnectionError(LLMError):
    pass


class InvalidRequestError(LLMError):
    pass


class UnsupportedFeatureError(LLMError):
    pass


class ProviderServerError(LLMError):
    pass


class ProtocolError(LLMError):
    pass


class MissingDependencyError(LLMError):
    pass


def translate_error(exc: Exception) -> LLMError:
    if isinstance(exc, LLMError):
        return exc
    status = getattr(exc, "status_code", None)
    native_code = getattr(exc, "code", None)
    if status is None and isinstance(native_code, int) and 400 <= native_code <= 599:
        status = native_code
    name = type(exc).__name__.lower()
    cls: type[LLMError] = LLMError
    if status in (401, 403):
        cls = AuthenticationError
    elif status == 429:
        cls = RateLimitError
    elif status and status >= 500:
        cls = ProviderServerError
    elif status and status >= 400:
        cls = InvalidRequestError
    elif "timeout" in name:
        cls = LLMTimeoutError
    elif "connect" in name:
        cls = LLMConnectionError
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {})
    retry_after = None
    try:
        retry_after = max(0.0, float(headers.get("retry-after") or 0))
    except TypeError, ValueError:
        pass
    return cls(
        "Provider request failed",
        status_code=status,
        code=str(native_code) if native_code is not None else None,
        request_id=getattr(exc, "request_id", None),
        retry_after=retry_after,
    )
