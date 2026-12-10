import json

import httpx
import pytest

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    TextBlock,
    ToolResultBlock,
)
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.factory import build_adapter
from tests.helpers.replay import run_replay


@pytest.mark.parametrize("provider", ["deepseek", "kimi"])
async def test_native_reasoning_state_survives_tool_result(provider):
    seen = []

    async def handler(r):
        seen.append(json.loads(r.content))
        message = {
            "role": "assistant",
            "content": None,
            "reasoning_content": "opaque reasoning",
            "tool_calls": [
                {
                    "id": "a",
                    "type": "function",
                    "function": {"name": "weather", "arguments": '{"city":"Seoul"}'},
                }
            ],
        }
        if len(seen) > 1:
            message = {"role": "assistant", "content": "sunny"}
        return httpx.Response(
            200,
            json={
                "id": "c",
                "created": 1,
                "model": "m",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if len(seen) == 1 else "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                    "prompt_cache_hit_tokens": 4,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cfg = ProviderConfig(
            provider=provider, model="m", api_key="test", capabilities={"tools": "supported"}
        )
        async with LLMClient(build_adapter(cfg, http_client=http)) as c:
            first = await c.generate(
                GenerateRequest(
                    messages=[Message(role="user", content=[TextBlock(text="weather?")])]
                )
            )
            follow = GenerateRequest(
                messages=[
                    Message(role="user", content=[TextBlock(text="weather?")]),
                    first.message,
                    Message(
                        role="tool", content=[ToolResultBlock(tool_call_id="a", content="sunny")]
                    ),
                ]
            )
            second = await c.generate(follow)
    assert seen[1]["messages"][1]["reasoning_content"] == "opaque reasoning"
    assert seen[1]["messages"][2]["tool_call_id"] == "a"
    assert second.text == "sunny"
    assert first.usage.total_tokens == 15 and first.usage.cache_read_tokens == 4


@pytest.mark.parametrize("provider", ["deepseek", "kimi"])
async def test_native_profile_text(provider):
    r = await run_replay(provider, "text")
    assert r.request_matches and r.response.text == "hello"


@pytest.mark.parametrize(
    "provider,model", [("deepseek", "deepseek-flash"), ("kimi", "kimi-k3.1-pro")]
)
async def test_unsupported_option_is_not_dropped(provider, model):
    from llm_provider_wrapper.errors import UnsupportedFeatureError

    config = ProviderConfig(provider=provider, model=model, api_key="test")
    async with LLMClient(build_adapter(config)) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(
                GenerateRequest(
                    messages=[Message(role="user", content=[TextBlock(text="x")])], temperature=0.2
                )
            )
