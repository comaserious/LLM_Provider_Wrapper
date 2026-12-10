import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
)
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.config import RetryPolicy
from llm_provider_wrapper.errors import (
    InvalidRequestError,
    UnsupportedFeatureError,
    translate_error,
)
from llm_provider_wrapper.factory import build_adapter
from llm_provider_wrapper.profiles.base import ProviderProfile
from llm_provider_wrapper.stream import TextDelta, ToolCallDelta
from tests.contracts.test_client import request
from tests.contracts.test_probe import profile
from tests.helpers.fake_adapter import FakeAdapter, reply
from tests.helpers.probe import run_probe
from tests.helpers.replay import run_replay


def test_connection_configuration_is_immutable():
    cfg = ProviderConfig(provider="local", model="m", base_url="http://one/v1")
    with pytest.raises(ValidationError):
        cfg.base_url = "http://two/v1"


async def test_sdk_and_native_state_share_immutable_endpoint():
    from llm_provider_wrapper.config import endpoint_id

    raw = json.loads(Path("tests/fixtures/providers/local-generic/text.json").read_text())[
        "native_responses"
    ][0]["body"]
    destinations = []

    async def handler(req):
        destinations.append(req.url.host)
        return httpx.Response(200, json=raw)

    cfg = ProviderConfig(provider="local", model="m", base_url="http://one/v1")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as a:
            r = await a.generate(request())
        cfg2 = cfg.model_copy(update={"base_url": "http://two/v1"})
        async with LLMClient(build_adapter(cfg2, http_client=http)) as b:
            with pytest.raises(InvalidRequestError):
                await b.generate(GenerateRequest(messages=[r.message]))
    assert r.continuation.endpoint_id == endpoint_id("http://one/v1")
    assert destinations == ["one"]


def tool_history(*, is_error=False):
    return [
        Message(
            role="assistant", content=[ToolCallBlock(id="c", name="weather", arguments_json="{}")]
        ),
        Message(
            role="tool",
            content=[ToolResultBlock(tool_call_id="c", content="failed", is_error=is_error)],
        ),
    ]


async def test_tool_history_requires_tool_support():
    cfg = ProviderConfig(
        provider="local",
        model="m",
        base_url="http://localhost/v1",
        capabilities={"tools": "unsupported"},
    )
    async with LLMClient(build_adapter(cfg)) as c:
        with pytest.raises(UnsupportedFeatureError):
            await c.generate(GenerateRequest(messages=tool_history()))


async def test_chat_rejects_unrepresentable_block_order_before_send():
    cfg = ProviderConfig(
        provider="local",
        model="m",
        base_url="http://localhost/v1",
        capabilities={"tools": "supported"},
    )
    req = GenerateRequest(
        messages=[
            Message(
                role="assistant",
                content=[
                    TextBlock(text="a"),
                    ToolCallBlock(id="c", name="weather", arguments_json="{}"),
                    TextBlock(text="b"),
                ],
            )
        ]
    )
    async with LLMClient(build_adapter(cfg)) as c:
        with pytest.raises(UnsupportedFeatureError):
            await c.generate(req)


@pytest.mark.parametrize("kind", ["chat", "responses"])
def test_tool_error_is_encoded_explicitly(kind):
    from llm_provider_wrapper.adapters.openai_chat import OpenAIChatAdapter
    from llm_provider_wrapper.adapters.openai_responses import OpenAIResponsesAdapter

    cls = OpenAIChatAdapter if kind == "chat" else OpenAIResponsesAdapter
    cfg = ProviderConfig(provider="openai", model="m")
    native = cls(cfg, ProviderProfile(kind)).build_request(
        GenerateRequest(messages=tool_history(is_error=True))
    )
    value = native["messages"][-1]["content"] if kind == "chat" else native["input"][-1]["output"]
    assert json.loads(value) == {"is_error": True, "content": "failed"}


async def test_failed_responses_preserve_code_usage_and_are_not_retried():
    seen = []

    async def handler(req):
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "id": "r",
                "object": "response",
                "created_at": 1,
                "model": "m",
                "status": "failed",
                "output": [],
                "error": {"code": "invalid_prompt", "message": "SECRET"},
                "usage": {"input_tokens": 20, "output_tokens": 8, "total_tokens": 28},
            },
        )

    cfg = ProviderConfig(
        provider="openai",
        model="m",
        api_key="test",
        retry=RetryPolicy(max_attempts=2, backoff_seconds=0),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as c:
            with pytest.raises(InvalidRequestError) as err:
                await c.generate(request())
    assert len(seen) == 1
    assert err.value.code == "invalid_prompt" and "SECRET" not in str(err.value)
    assert err.value.attempts[0].usage.total_tokens == 28


def test_gemini_tool_prompt_usage_is_input():
    u = ProviderProfile("gemini").normalize_usage(
        {
            "prompt_token_count": 10,
            "tool_use_prompt_token_count": 5,
            "candidates_token_count": 2,
            "thoughts_token_count": 1,
            "total_token_count": 18,
        }
    )
    assert (u.input_tokens, u.output_tokens, u.total_tokens) == (15, 3, 18)


@pytest.mark.parametrize(
    "kind,key",
    [("chat", "total_tokens"), ("responses", "total_tokens"), ("gemini", "total_token_count")],
)
def test_reported_total_survives_missing_breakdown(kind, key):
    u = ProviderProfile(kind).normalize_usage({key: 18})
    assert u.total_tokens == 18 and u.completeness == "partial"


async def test_probe_does_not_pass_missing_usage_and_records_observed_model():
    def factory(cfg, *, on_attempt):
        return LLMClient(FakeAdapter([reply("yes")], config=cfg), on_attempt=on_attempt)

    r = await run_probe(profile(), ["usage"], mode="local", client_factory=factory)
    assert r.results["usage"].status == "not_run"
    assert r.requested_model == "synthetic-model" and r.observed_models == ["m"]


async def test_probe_unknown_feature_is_not_unsupported():
    def factory(cfg, *, on_attempt):
        a = FakeAdapter([reply("yes")], config=cfg)
        a.capabilities.features["tools"] = "unknown"
        return LLMClient(a, on_attempt=on_attempt)

    r = await run_probe(profile(), ["tools"], mode="local", client_factory=factory)
    assert r.results["tools"].status == "not_run"


def test_missing_retry_after_preserves_backoff():
    from openai import RateLimitError

    req = httpx.Request("POST", "http://test")
    e = RateLimitError("limited", response=httpx.Response(429, request=req), body={})
    assert translate_error(e).retry_after is None
    e.response.headers["retry-after"] = "0"
    assert translate_error(e).retry_after == 0


@pytest.mark.parametrize("profile_id", ["local-generic", "openai", "anthropic", "gemini"])
async def test_stream_block_indices_match_final_content(profile_id):
    scenario = "stream" if profile_id == "local-generic" else "hidden_stream"
    r = await run_replay(profile_id, scenario, stream=True)
    for event in r.events:
        if isinstance(event, TextDelta):
            assert isinstance(r.response.message.content[event.block_index], TextBlock)
        elif isinstance(event, ToolCallDelta):
            assert isinstance(r.response.message.content[event.block_index], ToolCallBlock)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_non_finite_tool_arguments_are_not_executable(value):
    call = ToolCallBlock(id="c", name="f", arguments_json='{"x":' + value + "}")
    assert call.arguments is None and call.parse_error == "invalid_tool_arguments"


@pytest.mark.parametrize("raw_reason", ["SPII", "BLOCKLIST", "PROHIBITED_CONTENT"])
def test_gemini_candidate_block_reason_is_preserved(raw_reason):
    from llm_provider_wrapper.adapters.gemini_native import GeminiNativeAdapter

    a = GeminiNativeAdapter(ProviderConfig(provider="gemini", model="m"), ProviderProfile("gemini"))
    r = a.normalize(
        {"candidates": [{"content": {"role": "model", "parts": []}, "finish_reason": raw_reason}]}
    )
    assert r.finish_reason == "blocked" and r.provider_finish_reason == raw_reason


def test_gemini_prompt_block_reason_is_preserved():
    from llm_provider_wrapper.adapters.gemini_native import GeminiNativeAdapter

    a = GeminiNativeAdapter(ProviderConfig(provider="gemini", model="m"), ProviderProfile("gemini"))
    r = a.normalize({"prompt_feedback": {"block_reason": "BLOCKLIST"}})
    assert r.finish_reason == "blocked" and r.provider_finish_reason == "BLOCKLIST"
