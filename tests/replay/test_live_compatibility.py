import json
from pathlib import Path

import httpx
import pytest

from llm_provider_wrapper import GenerateRequest, Message, ProviderConfig, TextBlock
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.factory import build_adapter
from tests.helpers.replay import load_case, run_replay


async def test_google_api_key_environment_alias(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    received = []
    raw = json.loads(Path("tests/fixtures/providers/gemini/text.json").read_text())[
        "native_responses"
    ][0]["body"]

    async def handler(request):
        received.append(request.headers.get("x-goog-api-key"))
        return httpx.Response(200, json=raw)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(
            build_adapter(ProviderConfig(provider="gemini", model="m"), http_client=http)
        ) as client:
            result = await client.generate(
                GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="hello")])])
            )
    assert received == ["test-google-key"]
    assert result.text == "hello"


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "grok", "kimi"])
async def test_captured_live_response_normalization(provider):
    profile_id = "live-" + provider
    expected = load_case(profile_id, "text").common_response_expected
    result = await run_replay(profile_id, "text")
    assert result.request_matches
    for field, value in expected.items():
        actual = (
            getattr(result.response.usage, field)
            if field.endswith("_tokens")
            else getattr(result.response, field)
        )
        assert actual == value, field


def test_live_profile_accepts_google_key_alias(monkeypatch):
    from tests.helpers.profiles import load_profile

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    profile = load_profile(Path("tests/profiles/live-gemini.yaml"))
    assert profile.api_key_value() == "test-google-key"


@pytest.mark.parametrize("value", [0, 2])
@pytest.mark.parametrize("kind", ["anthropic", "responses", "chat"])
def test_detailed_usage_fields_are_subsets(kind, value):
    from llm_provider_wrapper.profiles.base import ProviderProfile

    if kind == "anthropic":
        raw = {
            "input_tokens": 10,
            "output_tokens": 5,
            "output_tokens_details": {"thinking_tokens": value},
        }
        field = "reasoning_tokens"
    elif kind == "responses":
        raw = {
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "input_tokens_details": {"cache_write_tokens": value},
        }
        field = "cache_write_tokens"
    else:
        raw = {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "prompt_tokens_details": {"cache_write_tokens": value},
        }
        field = "cache_write_tokens"
    usage = ProviderProfile(kind).normalize_usage(raw)
    assert getattr(usage, field) == value
    assert usage.total_tokens == 15


async def test_captured_insufficient_balance_is_not_retried():
    from llm_provider_wrapper import RetryPolicy
    from llm_provider_wrapper.errors import InvalidRequestError

    raw = json.loads(Path("tests/fixtures/providers/live-deepseek/error-402.json").read_text())
    attempts = []

    async def handler(request):
        attempts.append(request.url.host)
        return httpx.Response(raw["status_code"], json=raw["body"])

    cfg = ProviderConfig(
        provider="deepseek",
        model="deepseek-flash",
        api_key="fixture-key",
        retry=RetryPolicy(max_attempts=2, backoff_seconds=0),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            with pytest.raises(InvalidRequestError) as error:
                await client.generate(
                    GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="OK")])])
                )
    assert error.value.status_code == 402
    assert error.value.code == "insufficient_balance_error"
    assert len(attempts) == 1 and len(error.value.attempts) == 1
    assert error.value.attempts[0].usage.total_tokens is None
