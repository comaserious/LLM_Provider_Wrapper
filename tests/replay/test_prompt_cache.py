"""Cache policy through real SDK serialization; fixtures never prove a live hit."""

import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from llm_provider_wrapper import (
    GenerateRequest,
    PromptCacheConfig,
    ProviderConfig,
    get_prompt_cache_capabilities,
)
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import InvalidRequestError, UnsupportedFeatureError
from llm_provider_wrapper.factory import build_adapter


def request(cache=None, **kwargs):
    return GenerateRequest(
        messages=[{"role": "user", "content": [{"type": "text", "text": "OK"}]}],
        max_output_tokens=64,
        prompt_cache=cache,
        **kwargs,
    )


@pytest.mark.parametrize(
    "provider,model,transport,cache,expected",
    [
        (
            "anthropic",
            "claude-haiku-5-5",
            "anthropic_messages",
            {"mode": "auto"},
            {"cache_control": {"type": "ephemeral"}},
        ),
        (
            "anthropic",
            "claude-haiku-5-5",
            "anthropic_messages",
            {"mode": "auto", "ttl_seconds": 3600},
            {"cache_control": {"type": "ephemeral", "ttl": "1h"}},
        ),
        (
            "openai",
            "gpt-5.4",
            "openai_responses",
            {"mode": "auto", "ttl_seconds": 86400, "key": "agent-v1"},
            {"prompt_cache_retention": "24h", "prompt_cache_key": "agent-v1"},
        ),
        (
            "openai",
            "gpt-5.4",
            "openai_chat",
            {"mode": "auto", "ttl_seconds": 86400, "key": "agent-v1"},
            {"prompt_cache_retention": "24h", "prompt_cache_key": "agent-v1"},
        ),
        (
            "openai",
            "gpt-5.4-mini",
            "openai_responses",
            {"mode": "auto", "key": "agent-v1"},
            {"prompt_cache_key": "agent-v1"},
        ),
        ("openai", "gpt-5.4-mini", "openai_chat", {"mode": "auto"}, {}),
        (
            "kimi",
            "kimi-k3.1-pro",
            "openai_chat",
            {"mode": "auto", "ttl_seconds": 300},
            {"prompt_cache_options": {"mode": "implicit", "ttl": "5m"}},
        ),
        (
            "grok",
            "grok-4.7",
            "openai_responses",
            {"mode": "auto", "key": "agent-v1"},
            {"prompt_cache_key": "agent-v1"},
        ),
        ("grok", "grok-4.7", "openai_chat", {"mode": "auto"}, {}),
        ("deepseek", "deepseek-flash", "openai_chat", {"mode": "auto"}, {}),
        ("gemini", "gemini-3.1-flash-lite", "gemini_native", {"mode": "auto"}, {}),
    ],
)
async def test_auto_cache_sdk_wire_and_usage(provider, model, transport, cache, expected):
    seen = []
    fixture = provider if transport != "openai_chat" else "local-generic"
    raw = json.loads(Path(f"tests/fixtures/providers/{fixture}/text.json").read_text())[
        "native_responses"
    ][0]["body"]
    if provider == "anthropic":
        raw["usage"] = {
            "input_tokens": 10,
            "output_tokens": 2,
            "cache_read_input_tokens": 1024,
            "cache_creation_input_tokens": 512,
        }
    elif provider == "gemini":
        raw["usageMetadata"] = {
            "promptTokenCount": 1546,
            "candidatesTokenCount": 2,
            "totalTokenCount": 1548,
            "cachedContentTokenCount": 1024,
        }
    else:
        field = "input_tokens" if transport == "openai_responses" else "prompt_tokens"
        out = "output_tokens" if transport == "openai_responses" else "completion_tokens"
        raw["usage"] = {
            field: 1546,
            out: 2,
            "total_tokens": 1548,
            field + "_details": {"cached_tokens": 1024, "cache_write_tokens": 512},
        }
        if provider == "deepseek":
            raw["usage"].pop(field + "_details")
            raw["usage"]["prompt_cache_hit_tokens"] = 1024

    async def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=raw)

    cfg = ProviderConfig(provider=provider, model=model, transport=transport, api_key="test")
    req = request(cache)
    before = req.model_dump_json()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            result = await client.generate(req)
    wire = seen[0]
    for k, v in expected.items():
        assert wire[k] == v
    cache_keys = {
        "cache_control",
        "prompt_cache_retention",
        "prompt_cache_key",
        "prompt_cache_options",
    }
    assert cache_keys.intersection(wire) == set(expected)
    assert req.model_dump_json() == before
    assert result.usage.input_tokens == 1546 and result.usage.cache_read_tokens == 1024
    assert result.usage.total_tokens == 1548
    assert result.usage.cache_write_tokens == (None if provider in {"gemini", "deepseek"} else 512)


@pytest.mark.parametrize(
    "provider,model,cache",
    [
        ("local", "unreviewed", {"mode": "auto"}),
        ("openai", "future-model", {"mode": "auto"}),
        ("openai", "gpt-5.4-mini", {"mode": "auto", "ttl_seconds": 86400}),
        ("gemini", "gemini-3.1-flash-lite", {"mode": "auto", "key": "x"}),
        ("gemini", "gemini-3.1-flash-lite", {"mode": "auto", "ttl_seconds": 300}),
        ("deepseek", "deepseek-flash", {"mode": "auto", "key": "x"}),
        ("kimi", "kimi-k3.1-pro", {"mode": "auto", "ttl_seconds": 600}),
    ],
)
async def test_unverified_or_unsupported_cache_fails_before_http(provider, model, cache):
    async with LLMClient(
        build_adapter(
            ProviderConfig(
                provider=provider,
                model=model,
                api_key="test",
                **({"base_url": "http://localhost:11434/v1"} if provider == "local" else {}),
            )
        )
    ) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(request(cache))


@pytest.mark.parametrize(
    "data",
    [
        {"mode": "off"},
        {"mode": "auto", "ttl_seconds": True},
        {"mode": "auto", "ttl_seconds": 0},
        {"mode": "auto", "key": ""},
        {"ttl_seconds": 300},
        {"key": "x"},
    ],
)
def test_invalid_cache_config(data):
    with pytest.raises(ValidationError):
        PromptCacheConfig(**data)


def test_default_preserves_native_escape_and_auto_rejects_conflict():
    cfg = ProviderConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        api_key="test",
        allowed_provider_options={"cache_control"},
    )
    native = {"cache_control": {"type": "ephemeral", "ttl": "1h"}}
    adapter = build_adapter(cfg)
    for control in (None, {"mode": "provider_default"}):
        assert (
            adapter.build_request(request(control, provider_options=native))["extra_body"] == native
        )
    with pytest.raises(InvalidRequestError):
        adapter.build_request(request({"mode": "auto"}, provider_options=native))


def test_profile_exposes_unknown_and_model_specific_retention():
    default = get_prompt_cache_capabilities(ProviderConfig(provider="openai", model="gpt-5.4-mini"))
    assert default.status == "supported" and default.enabled_by_default is True
    assert default.ttl_seconds == () and default.min_prefix_tokens is None
    extended = get_prompt_cache_capabilities(ProviderConfig(provider="openai", model="gpt-5.4"))
    assert extended.ttl_seconds == (86400,)
    unknown = get_prompt_cache_capabilities(
        ProviderConfig(provider="local", model="test", base_url="http://localhost:11434/v1")
    )
    assert unknown.status == "unknown" and unknown.enabled_by_default is None


@pytest.mark.parametrize(
    "provider,model,transport,fixture,read,write,total",
    [
        ("anthropic", "claude-haiku-5-5", "anthropic_messages", "anthropic", 20, 30, 65),
        ("gemini", "gemini-3.1-flash-lite", "gemini_native", "gemini", 4, None, 28),
        ("openai", "gpt-5.4-mini", "openai_responses", "openai", 4, None, 28),
        ("openai", "gpt-5.4-mini", "openai_chat", "local-generic", 4, None, 28),
    ],
)
async def test_auto_policy_preserves_stream_cache_usage(
    provider, model, transport, fixture, read, write, total
):
    events = json.loads(Path(f"tests/fixtures/providers/{fixture}/stream.json").read_text())[
        "native_responses"
    ][0]["events"]
    if transport == "openai_chat":
        for event in events:
            if isinstance(event["data"], dict) and event["data"].get("usage"):
                event["data"]["usage"]["prompt_tokens_details"] = {"cached_tokens": 4}
    wire = "".join(
        (f"event: {e['event']}\n" if e.get("event") else "")
        + f"data: {json.dumps(e['data']) if e['data'] != '[DONE]' else '[DONE]'}\n\n"
        for e in events
    )

    def handler(req):
        body = json.loads(req.content)
        if provider == "anthropic":
            assert body["cache_control"] == {"type": "ephemeral"}
        if transport == "openai_chat":
            assert body["stream_options"]["include_usage"] is True
        return httpx.Response(200, text=wire, headers={"content-type": "text/event-stream"})

    cfg = ProviderConfig(provider=provider, model=model, transport=transport, api_key="test")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            async with client.stream(request({"mode": "auto"})) as stream:
                result = [event async for event in stream]
    response = result[-1].response
    assert response.usage.cache_read_tokens == read
    assert response.usage.cache_write_tokens == write
    assert response.usage.total_tokens == total
    assert response.attempts[0].usage.cache_read_tokens == read


def test_incompatible_cache_custom_profiles_are_rejected():
    from llm_provider_wrapper import ModelProfile

    for cache in [
        {"status": "unknown", "key_supported": True},
        {
            "status": "supported",
            "strategy": "anthropic_auto",
            "enabled_by_default": False,
            "ttl_seconds": [600],
        },
        {"status": "supported", "strategy": "anthropic_auto", "enabled_by_default": False},
    ]:
        with pytest.raises(ValidationError):
            ModelProfile(
                id="invalid-cache",
                provider="local",
                models=("m",),
                transports=("openai_chat",),
                prompt_cache=cache,
            )
