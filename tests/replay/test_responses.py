import pytest

from tests.helpers.replay import run_replay


@pytest.mark.parametrize("profile", ["openai", "grok"])
async def test_responses_native_request_and_response(profile):
    r = await run_replay(profile, "text")
    assert r.request_matches
    assert r.response.text == "hello" and r.response.usage.total_tokens == 28
    assert r.response.usage.reasoning_tokens == 3


async def test_responses_stream_completion_has_final_usage():
    r = await run_replay("openai", "stream", stream=True)
    assert r.request_matches
    assert r.response.text == "hello" and r.response.usage.total_tokens == 28


async def test_tool_roundtrip_replays_native_items_once():
    from llm_provider_wrapper import (
        GenerateRequest,
        Message,
        ProviderConfig,
        TextBlock,
        ToolResultBlock,
    )
    from llm_provider_wrapper.adapters.openai_responses import OpenAIResponsesAdapter
    from llm_provider_wrapper.profiles.base import ProviderProfile

    cfg = ProviderConfig(provider="openai", model="m", api_key="test")
    adapter = OpenAIResponsesAdapter(cfg, ProviderProfile("responses"))
    raw = {
        "id": "r",
        "status": "completed",
        "output": [
            {"id": "rs", "type": "reasoning", "summary": [], "encrypted_content": "opaque"},
            {
                "id": "fc",
                "type": "function_call",
                "call_id": "c",
                "name": "weather",
                "arguments": "{}",
            },
        ],
    }
    response = adapter.normalize(raw)
    follow = GenerateRequest(
        messages=[
            Message(role="user", content=[TextBlock(text="hi")]),
            response.message,
            Message(role="tool", content=[ToolResultBlock(tool_call_id="c", content="sunny")]),
        ]
    )
    native = adapter.build_request(follow)
    assert [x["type"] for x in native["input"] if "type" in x] == [
        "reasoning",
        "function_call",
        "function_call_output",
    ]
    assert native["input"][1]["encrypted_content"] == "opaque"
