from collections.abc import Mapping
from typing import Any

from ..capabilities import Capabilities
from ..config import ProviderConfig
from ..errors import InvalidRequestError, UnsupportedFeatureError
from ..models import GenerateRequest
from ..prompt_cache import map_prompt_cache
from ..reasoning import map_reasoning
from ..registry import get_model_profile, get_provider_definition, get_transport_definition
from ..structured import map_output_format
from ..usage import TokenUsage

RESERVED = {
    "model",
    "messages",
    "input",
    "contents",
    "system",
    "system_instruction",
    "instructions",
    "tools",
    "tool_choice",
    "tool_config",
    "stream",
    "stream_options",
    "max_tokens",
    "max_completion_tokens",
    "max_output_tokens",
    "temperature",
    "top_p",
    "stop",
    "stop_sequences",
    "base_url",
    "api_key",
    "extra_headers",
    "extra_query",
    "extra_body",
    "timeout",
    "http_options",
    "automatic_function_calling",
    "store",
    "previous_response_id",
    "include",
    "candidate_count",
    "n",
}


def count(raw, key):
    value = raw.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class ProviderProfile:
    def __init__(self, kind: str = "chat"):
        self.kind = kind

    def capabilities_for(self, config: ProviderConfig) -> Capabilities:
        # Features whose support varies by model remain unknown until explicitly declared.
        features = {
            "text": "supported",
            "stream": "supported",
            "tools": "unknown",
            "parallel_tools": "unknown",
            "usage": "unknown",
        }
        provider = get_provider_definition(config.provider)
        if provider:
            features.update(provider.feature_overrides)
        features.update(get_model_profile(config).features)
        features.update(config.capabilities)
        options = set(get_transport_definition(config.transport).options)
        return Capabilities.model_validate({"features": features, "options": options})

    def validate_options(self, request: GenerateRequest, config: ProviderConfig) -> None:
        allowed = set(config.allowed_provider_options)
        allowed.update(get_transport_definition(config.transport).native_options)
        provider = get_provider_definition(config.provider)
        if provider and config.transport is not None:
            allowed.update(provider.native_options.get(config.transport, ()))
        if RESERVED & request.provider_options.keys():
            raise InvalidRequestError("Provider options conflict with common or transport fields")
        if request.provider_options.keys() - allowed:
            raise UnsupportedFeatureError(
                "Provider option must be explicitly allowed for this model"
            )
        self.native_options(request, config)

    def native_options(self, request: GenerateRequest, config: ProviderConfig) -> dict[str, Any]:
        result = dict(request.provider_options)
        for mapped in (
            map_reasoning(request, config),
            map_output_format(request, config),
            map_prompt_cache(request, config),
        ):
            for key, value in mapped.items():
                previous = result.get(key)
                if key == "output_config" and isinstance(previous, dict):
                    result[key] = {**previous, **value}
                else:
                    result[key] = value
        return result

    def map_options(self, request: GenerateRequest, config: ProviderConfig) -> dict[str, Any]:
        self.validate_options(request, config)
        options = {
            k: getattr(request, k)
            for k in ("temperature", "top_p", "stop")
            if getattr(request, k) is not None
        }
        limit = request.max_output_tokens or config.default_max_output_tokens
        if limit:
            options["max_output_tokens"] = limit
        if self.kind == "anthropic" and limit is None:
            raise InvalidRequestError("max_output_tokens is required for this endpoint")
        return options

    def normalize_usage(
        self, raw_usage: Mapping, *, previous: TokenUsage | None = None
    ) -> TokenUsage:
        raw = {**(previous.provider_usage if previous else {}), **dict(raw_usage)}
        if not raw:
            return TokenUsage()
        cache_read = cache_write = reasoning = None
        if self.kind == "anthropic":
            base = count(raw, "input_tokens")
            cache_read, cache_write = (
                count(raw, "cache_read_input_tokens"),
                count(raw, "cache_creation_input_tokens"),
            )
            input_tokens = (
                base + (cache_read or 0) + (cache_write or 0) if base is not None else None
            )
            output_tokens = count(raw, "output_tokens")
            reasoning = count(raw.get("output_tokens_details") or {}, "thinking_tokens")
        elif self.kind == "gemini":
            input_tokens = count(raw, "prompt_token_count")
            if input_tokens is not None:
                input_tokens += count(raw, "tool_use_prompt_token_count") or 0
            total = count(raw, "total_token_count")
            reasoning = count(raw, "thoughts_token_count")
            cache_read = count(raw, "cached_content_token_count")
            output_tokens = (
                total - input_tokens
                if total is not None and input_tokens is not None and total >= input_tokens
                else None
            )
        else:
            input_tokens = count(
                raw, "input_tokens" if self.kind == "responses" else "prompt_tokens"
            )
            output_tokens = count(
                raw, "output_tokens" if self.kind == "responses" else "completion_tokens"
            )
            input_details = (
                raw.get(
                    "input_tokens_details" if self.kind == "responses" else "prompt_tokens_details"
                )
                or {}
            )
            output_details = (
                raw.get(
                    "output_tokens_details"
                    if self.kind == "responses"
                    else "completion_tokens_details"
                )
                or {}
            )
            cache_read = count(input_details, "cached_tokens")
            cache_write = count(input_details, "cache_write_tokens")
            if cache_read is None:
                cache_read = count(raw, "prompt_cache_hit_tokens")
            reasoning = count(output_details, "reasoning_tokens")
        total = (
            input_tokens + output_tokens
            if input_tokens is not None and output_tokens is not None
            else count(raw, "total_token_count" if self.kind == "gemini" else "total_tokens")
            if self.kind in {"gemini", "chat", "responses"}
            else None
        )
        values = (input_tokens, output_tokens, total, cache_read, cache_write, reasoning)
        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            reasoning_tokens=reasoning,
            source="reported" if any(v is not None for v in values) else "unavailable",
            completeness="complete"
            if total is not None and input_tokens is not None and output_tokens is not None
            else "partial"
            if any(v is not None for v in values)
            else "unavailable",
            provider_usage=raw,
        )
