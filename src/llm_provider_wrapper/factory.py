import os
from typing import Any

from .adapters.base import ProviderAdapter
from .client import AttemptCallback, LLMClient
from .config import ProviderConfig
from .errors import InvalidRequestError, MissingDependencyError, UnsupportedFeatureError
from .profiles.base import ProviderProfile
from .profiles.local import SERVER_PROFILES
from .registry import get_provider_definition, list_providers

KEY_ENV = {p.id: p.key_envs[0] for p in list_providers() if p.key_envs and p.id != "local"}


def build_adapter(config: ProviderConfig, *, http_client: Any = None) -> ProviderAdapter:
    provider = get_provider_definition(config.provider)
    key = (
        config.api_key.get_secret_value()
        if config.api_key
        else next((os.environ[name] for name in provider.key_envs if os.getenv(name)), None)
        if provider
        else None
    )
    if config.provider == "local":
        if config.server_profile not in SERVER_PROFILES:
            raise InvalidRequestError("Unknown server profile")
        key = key or "local"
    if not key:
        raise InvalidRequestError("API key required for selected provider")
    if config.transport in {"openai_chat", "openai_responses"}:
        try:
            from openai import AsyncOpenAI
        except ImportError:
            raise MissingDependencyError("Install llm-provider-wrapper[openai]") from None
        sdk = AsyncOpenAI(
            api_key=key,
            base_url=config.base_url,
            max_retries=0,
            timeout=config.timeout_seconds,
            **({"http_client": http_client} if http_client else {}),
        )
        if config.transport == "openai_chat":
            from .adapters.openai_chat import OpenAIChatAdapter
            from .profiles.deepseek import DeepSeekProfile
            from .profiles.kimi import KimiProfile
            from .profiles.openai import OpenAIProfile

            profile = {
                "deepseek": DeepSeekProfile,
                "kimi": KimiProfile,
                "openai": OpenAIProfile,
            }.get(provider.validation_profile if provider else "generic", ProviderProfile)("chat")
            return OpenAIChatAdapter(config, profile, sdk)
        from .adapters.openai_responses import OpenAIResponsesAdapter
        from .profiles.openai import OpenAIProfile

        profile = (
            OpenAIProfile("responses")
            if provider and provider.validation_profile == "openai"
            else ProviderProfile("responses")
        )
        return OpenAIResponsesAdapter(config, profile, sdk)
    if config.transport == "anthropic_messages":
        try:
            from anthropic import AsyncAnthropic
        except ImportError:
            raise MissingDependencyError("Install llm-provider-wrapper[anthropic]") from None
        from .adapters.anthropic_messages import AnthropicMessagesAdapter
        from .profiles.anthropic import AnthropicProfile

        anthropic_sdk = AsyncAnthropic(
            api_key=key,
            base_url=config.base_url,
            max_retries=0,
            timeout=config.timeout_seconds,
            **({"http_client": http_client} if http_client else {}),
        )
        return AnthropicMessagesAdapter(config, AnthropicProfile("anthropic"), anthropic_sdk)
    if config.transport == "gemini_native":
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            raise MissingDependencyError("Install llm-provider-wrapper[gemini]") from None
        from .adapters.gemini_native import GeminiNativeAdapter

        options = types.HttpOptions(
            base_url=config.base_url,
            timeout=int(config.timeout_seconds * 1000),
            retry_options=types.HttpRetryOptions(attempts=1),
            **({"httpx_async_client": http_client} if http_client else {}),
        )
        google_sdk = genai.Client(api_key=key, http_options=options)
        return GeminiNativeAdapter(config, ProviderProfile("gemini"), google_sdk)
    raise UnsupportedFeatureError("Transport is not implemented")


def create_client(
    config: ProviderConfig, *, on_attempt: AttemptCallback | None = None
) -> LLMClient:
    return LLMClient(build_adapter(config), on_attempt=on_attempt)
