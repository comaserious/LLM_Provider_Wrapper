"""Catch dropped reasoning controls, semantic downgrades and native overrides at the SDK wire."""

import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from llm_provider_wrapper import GenerateRequest, ProviderConfig
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import InvalidRequestError, UnsupportedFeatureError
from llm_provider_wrapper.factory import build_adapter


def request(reasoning=None, **extra):
    return GenerateRequest(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hello"}]}],
        max_output_tokens=4096,
        **({"reasoning": reasoning} if reasoning is not None else {}),
        **extra,
    )


@pytest.mark.parametrize(
    "provider,model,transport,reasoning,fields",
    [
        (
            "openai",
            "gpt-5.4-mini",
            "openai_responses",
            {"enabled": False},
            {"reasoning": {"effort": "none"}},
        ),
        (
            "openai",
            "gpt-5.4-mini",
            "openai_chat",
            {"enabled": True, "effort": "high"},
            {"reasoning_effort": "high"},
        ),
        ("openai", "gpt-5.4-mini", "openai_chat", {"enabled": False}, {"reasoning_effort": "none"}),
        (
            "openai",
            "gpt-5.4-mini",
            "openai_responses",
            {"enabled": True},
            {"reasoning": {"effort": "medium"}},
        ),
        (
            "openai",
            "gpt-5-mini",
            "openai_responses",
            {"effort": "minimal"},
            {"reasoning": {"effort": "minimal"}},
        ),
        (
            "grok",
            "grok-4.7",
            "openai_responses",
            {"effort": "xhigh"},
            {"reasoning": {"effort": "xhigh"}},
        ),
        (
            "deepseek",
            "deepseek-flash",
            "openai_chat",
            {"enabled": False},
            {"thinking": {"type": "disabled"}},
        ),
        (
            "deepseek",
            "deepseek-v4-pro",
            "openai_chat",
            {"effort": "max"},
            {"thinking": {"type": "enabled"}, "reasoning_effort": "max"},
        ),
        ("kimi", "kimi-k3.1-pro", "openai_chat", {"effort": "low"}, {"reasoning_effort": "low"}),
        ("kimi", "kimi-k3.1-pro", "openai_chat", {"enabled": True}, {"reasoning_effort": "max"}),
        (
            "kimi",
            "kimi-k2.5",
            "openai_chat",
            {"enabled": False},
            {"thinking": {"type": "disabled"}},
        ),
        (
            "anthropic",
            "claude-haiku-5-5",
            "anthropic_messages",
            {"effort": "high"},
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}},
        ),
        (
            "anthropic",
            "claude-haiku-5-5",
            "anthropic_messages",
            {"enabled": False},
            {"thinking": {"type": "disabled"}},
        ),
        (
            "anthropic",
            "claude-haiku-4-5",
            "anthropic_messages",
            {"budget_tokens": 2048},
            {"thinking": {"type": "enabled", "budget_tokens": 2048}},
        ),
        (
            "gemini",
            "gemini-3.1-flash-lite",
            "gemini_native",
            {"effort": "low"},
            {"generationConfig": {"thinkingConfig": {"thinking_level": "LOW"}}},
        ),
        (
            "gemini",
            "gemini-2.5-flash",
            "gemini_native",
            {"enabled": False},
            {"generationConfig": {"thinkingConfig": {"thinking_budget": 0}}},
        ),
        (
            "gemini",
            "gemini-2.5-flash",
            "gemini_native",
            {"budget_tokens": 2048},
            {"generationConfig": {"thinkingConfig": {"thinking_budget": 2048}}},
        ),
    ],
)
async def test_reasoning_survives_actual_sdk_serialization(
    provider, model, transport, reasoning, fields
):
    seen = []
    fixture = provider if transport != "openai_chat" else "local-generic"
    raw = json.loads(Path(f"tests/fixtures/providers/{fixture}/text.json").read_text())[
        "native_responses"
    ][0]["body"]

    async def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=raw)

    cfg = ProviderConfig(provider=provider, model=model, transport=transport, api_key="test")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            result = await client.generate(request(reasoning))
    assert result.text == "hello"
    for key, value in fields.items():
        if key == "generationConfig":
            assert seen[0][key]["thinkingConfig"] == value["thinkingConfig"]
        else:
            assert seen[0][key] == value
    assert "enabled" not in seen[0] and "budget_tokens" not in seen[0]


@pytest.mark.parametrize(
    "value",
    [
        {"enabled": False, "effort": "low"},
        {"enabled": False, "budget_tokens": 1024},
        {"effort": "low", "budget_tokens": 1024},
        {"budget_tokens": 0},
        {"budget_tokens": True},
        {"enabled": "false"},
        {"effort": "ultra"},
    ],
)
def test_contradictory_or_ambiguous_common_controls_are_rejected(value):
    with pytest.raises(ValidationError):
        request(value)


@pytest.mark.parametrize(
    "provider,model,reasoning",
    [
        ("openai", "gpt-5-mini", {"enabled": False}),
        ("openai", "gpt-5.4-mini", {"effort": "minimal"}),
        ("openai", "gpt-5.4-mini", {"budget_tokens": 1024}),
        ("grok", "grok-4.7", {"enabled": False}),
        ("kimi", "kimi-k3.1-pro", {"enabled": False}),
        ("kimi", "kimi-k3.1-pro", {"effort": "medium"}),
        ("deepseek", "deepseek-flash", {"effort": "medium"}),
        ("gemini", "gemini-3.1-flash-lite", {"enabled": False}),
        ("gemini", "gemini-2.5-pro", {"enabled": False}),
        ("gemini", "gemini-3.1-flash-lite", {"budget_tokens": 1024}),
        ("anthropic", "claude-haiku-4-5", {"effort": "high"}),
        ("anthropic", "claude-haiku-5-5", {"budget_tokens": 1024}),
        ("openai", "gpt-future", {"enabled": True}),
        ("openai", "gpt-5.4-mini-impostor", {"enabled": True}),
    ],
)
async def test_unsupported_reasoning_fails_before_any_network_call(provider, model, reasoning):
    cfg = ProviderConfig(provider=provider, model=model, api_key="test")
    async with LLMClient(build_adapter(cfg)) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(request(reasoning))


@pytest.mark.parametrize(
    "native",
    [
        {"reasoning_effort": "high"},
        {"reasoning": {"effort": "none"}},
    ],
)
async def test_common_reasoning_cannot_be_overridden_by_native_options(native):
    cfg = ProviderConfig(
        provider="openai",
        model="gpt-5.4-mini",
        api_key="test",
        allowed_provider_options=set(native),
    )
    async with LLMClient(build_adapter(cfg)) as client:
        with pytest.raises(InvalidRequestError):
            await client.generate(request({"effort": "low"}, provider_options=native))


def test_no_common_control_preserves_native_options_and_model_default():
    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test")
    adapter = build_adapter(cfg)
    body = adapter.build_request(request())
    assert "reasoning" not in body and "extra_body" not in body
    body = adapter.build_request(request(provider_options={"reasoning": {"effort": "high"}}))
    assert body["extra_body"]["reasoning"]["effort"] == "high"


def test_common_control_roundtrips_and_does_not_mutate_request():
    req = request({"effort": "low"})
    assert GenerateRequest.model_validate_json(req.model_dump_json()).reasoning.effort == "low"
    before = req.model_dump_json()
    build_adapter(
        ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test")
    ).build_request(req)
    assert req.model_dump_json() == before


def test_anthropic_budget_must_leave_room_for_visible_output():
    cfg = ProviderConfig(provider="anthropic", model="claude-haiku-4-5", api_key="test")
    with pytest.raises(InvalidRequestError):
        build_adapter(cfg).build_request(request({"budget_tokens": 4096}))


def test_deepseek_sampling_checks_resolved_common_thinking_mode():
    cfg = ProviderConfig(provider="deepseek", model="deepseek-flash", api_key="test")
    body = build_adapter(cfg).build_request(request({"enabled": False}, temperature=0.5))
    assert body["temperature"] == 0.5 and body["extra_body"]["thinking"]["type"] == "disabled"
    with pytest.raises(UnsupportedFeatureError):
        build_adapter(cfg).build_request(request({"enabled": True}, temperature=0.5))


def test_anthropic_native_format_is_preserved_and_effort_cannot_override_common():
    cfg = ProviderConfig(provider="anthropic", model="claude-haiku-5-5", api_key="test")
    adapter = build_adapter(cfg)
    body = adapter.build_request(
        request(
            {"effort": "low"},
            provider_options={
                "output_config": {"format": {"type": "json_schema", "schema": {"type": "object"}}}
            },
        )
    )
    assert body["extra_body"]["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    with pytest.raises(InvalidRequestError):
        adapter.build_request(
            request({"effort": "low"}, provider_options={"output_config": {"effort": "high"}})
        )


@pytest.mark.parametrize(
    "provider,model,reasoning",
    [
        ("anthropic", "claude-haiku-4-5", {"budget_tokens": 1023}),
        ("gemini", "gemini-2.5-flash-lite", {"budget_tokens": 511}),
        ("gemini", "gemini-2.5-pro", {"budget_tokens": 32769}),
    ],
)
def test_out_of_range_budget_cannot_reach_provider(provider, model, reasoning):
    adapter = build_adapter(ProviderConfig(provider=provider, model=model, api_key="test"))
    with pytest.raises(InvalidRequestError):
        adapter.build_request(request(reasoning))


def test_default_budget_and_declared_output_limit_are_honored():
    adapter = build_adapter(
        ProviderConfig(provider="anthropic", model="claude-haiku-4-5", api_key="test")
    )
    body = adapter.build_request(request({"enabled": True}))
    assert body["extra_body"]["thinking"]["budget_tokens"] == 1024
    assert body["max_tokens"] == 4096


def test_reasoning_model_snapshot_keeps_controls_and_public_metadata_is_independent():
    from llm_provider_wrapper import ReasoningConfig, get_reasoning_capabilities

    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini-2026-03-17", api_key="test")
    req = request(ReasoningConfig(enabled=False))
    assert build_adapter(cfg).build_request(req)["extra_body"]["reasoning"]["effort"] == "none"
    caps = get_reasoning_capabilities(cfg)
    caps.can_disable = False
    assert get_reasoning_capabilities(cfg).can_disable is True


@pytest.mark.parametrize("model", ["claude-haiku-4-5", "claude-sonnet-4-6"])
@pytest.mark.parametrize("sampling", [{"temperature": 0.3}, {"top_p": 0.5}])
async def test_older_claude_thinking_rejects_ignored_or_invalid_sampling_before_network(
    model, sampling
):
    cfg = ProviderConfig(provider="anthropic", model=model, api_key="test")
    async with LLMClient(build_adapter(cfg)) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(request({"enabled": True}, **sampling))


def test_claude_budget_thinking_does_not_block_supported_top_p_or_off_sampling():
    adapter = build_adapter(
        ProviderConfig(provider="anthropic", model="claude-haiku-4-5", api_key="test")
    )
    assert adapter.build_request(request({"enabled": True}, top_p=0.95))["top_p"] == 0.95
    assert adapter.build_request(request({"enabled": False}, temperature=0.3))["temperature"] == 0.3
