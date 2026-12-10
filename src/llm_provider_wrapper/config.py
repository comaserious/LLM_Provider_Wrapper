import hashlib
from typing import Literal, cast
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, SecretStr, model_validator

from .models import StrictModel

Transport = Literal["openai_chat", "openai_responses", "anthropic_messages", "gemini_native"]
DEFAULTS = {
    "openai": ("openai_responses", "https://api.openai.com/v1"),
    "anthropic": ("anthropic_messages", "https://api.anthropic.com"),
    "gemini": ("gemini_native", "https://generativelanguage.googleapis.com"),
    "grok": ("openai_responses", "https://api.x.ai/v1"),
    "deepseek": ("openai_chat", "https://api.deepseek.com/v1"),
    "kimi": ("openai_chat", "https://api.moonshot.ai/v1"),
    "local": ("openai_chat", None),
}


def endpoint_id(base_url: str) -> str:
    p = urlsplit(base_url)
    canonical = urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))
    return hashlib.sha256(canonical.encode()).hexdigest()


class RetryPolicy(StrictModel):
    max_attempts: int = Field(default=1, ge=1, le=10)
    backoff_seconds: float = Field(default=0.2, ge=0)
    max_delay_seconds: float = Field(default=30, ge=0)


class ProviderConfig(StrictModel):
    provider: str
    model: str = Field(min_length=1)
    transport: Transport | None = None
    base_url: str | None = None
    server_profile: str = "generic"
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=60, gt=0)
    default_max_output_tokens: int | None = Field(default=None, gt=0)
    usage_callback_timeout_seconds: float = Field(default=5, gt=0)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    capabilities: dict[str, Literal["supported", "unsupported", "unknown"]] = Field(
        default_factory=dict
    )
    allowed_provider_options: set[str] = Field(default_factory=set)

    @model_validator(mode="after")
    def resolve(self):
        defaults = DEFAULTS.get(self.provider)
        if self.transport is None:
            if defaults is None:
                raise ValueError("custom provider requires explicit transport")
            self.transport = cast(Transport, defaults[0])
        if self.base_url is None and defaults:
            self.base_url = defaults[1]
        if not self.base_url:
            raise ValueError("explicit base_url required")
        p = urlsplit(self.base_url)
        if (
            p.scheme not in {"http", "https"}
            or not p.hostname
            or p.username
            or p.password
            or p.query
            or p.fragment
        ):
            raise ValueError(
                "base_url must be an http(s) endpoint without credentials, query or fragment"
            )
        return self
