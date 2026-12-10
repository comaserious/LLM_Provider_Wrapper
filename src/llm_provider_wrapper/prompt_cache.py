"""Reviewed mappings for automatic prompt caching, with no extra calls or padding."""

from typing import Any

from .config import ProviderConfig
from .errors import InvalidRequestError, UnsupportedFeatureError
from .models import GenerateRequest
from .registry import PromptCacheCapabilities, get_model_profile


def get_prompt_cache_capabilities(config: ProviderConfig) -> PromptCacheCapabilities:
    return get_model_profile(config).prompt_cache


def map_prompt_cache(request: GenerateRequest, config: ProviderConfig) -> dict[str, Any]:
    control = request.prompt_cache
    if control is None or control.mode == "provider_default":
        return {}
    conflicting = {
        "cache_control",
        "prompt_cache_key",
        "prompt_cache_retention",
        "prompt_cache_options",
        "cached_content",
        "cachedContent",
    }
    if conflicting & request.provider_options.keys():
        raise InvalidRequestError("Common prompt cache conflicts with native cache options")
    support = get_prompt_cache_capabilities(config)
    if support.status != "supported":
        raise UnsupportedFeatureError(
            "Automatic prompt caching is unverified for this model/transport",
            code="prompt_cache_unknown",
        )
    if control.ttl_seconds is not None and control.ttl_seconds not in support.ttl_seconds:
        raise UnsupportedFeatureError(
            "Cache TTL is unsupported for this model/transport", code="prompt_cache_ttl_unsupported"
        )
    if control.key is not None and not support.key_supported:
        raise UnsupportedFeatureError(
            "Cache key is unsupported for this model/transport", code="prompt_cache_key_unsupported"
        )
    if support.strategy == "anthropic_auto":
        cache: dict[str, Any] = {"type": "ephemeral"}
        if control.ttl_seconds is not None:
            cache["ttl"] = {300: "5m", 3600: "1h"}[control.ttl_seconds]
        return {"cache_control": cache}
    if support.strategy == "kimi_implicit":
        options = {"mode": "implicit"}
        if control.ttl_seconds is not None:
            options["ttl"] = {300: "5m", 3600: "1h"}[control.ttl_seconds]
        return {"prompt_cache_options": options}
    result: dict[str, Any] = {}
    if control.key is not None:
        result["prompt_cache_key"] = control.key
    if control.ttl_seconds is not None:
        result["prompt_cache_retention"] = "24h"
    return result
