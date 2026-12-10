from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    TextBlock,
    ToolResultBlock,
)
from tests.helpers.replay import run_replay


async def test_cache_usage_is_normalized_without_double_counting():
    r = await run_replay("anthropic", "text")
    assert r.request_matches and r.response.text == "hello"
    assert r.response.usage.input_tokens == 60
    assert r.response.usage.output_tokens == 5
    assert r.response.usage.total_tokens == 65


async def test_stream_tail_updates_output_only():
    r = await run_replay("anthropic", "stream", stream=True)
    assert r.request_matches and r.response.text == "hello"
    assert r.response.usage.total_tokens == 65


def test_thinking_signature_replayed_once():
    from llm_provider_wrapper.adapters.anthropic_messages import AnthropicMessagesAdapter
    from llm_provider_wrapper.profiles.base import ProviderProfile

    a = AnthropicMessagesAdapter(
        ProviderConfig(provider="anthropic", model="m", api_key="test"),
        ProviderProfile("anthropic"),
    )
    raw = {
        "id": "r",
        "role": "assistant",
        "model": "m",
        "stop_reason": "tool_use",
        "content": [
            {"type": "thinking", "thinking": "private", "signature": "signed"},
            {"type": "tool_use", "id": "c", "name": "weather", "input": {}},
        ],
    }
    r = a.normalize(raw)
    request = GenerateRequest(
        messages=[
            Message(role="user", content=[TextBlock(text="hi")]),
            r.message,
            Message(role="tool", content=[ToolResultBlock(tool_call_id="c", content="sunny")]),
        ],
        max_output_tokens=128,
    )
    native = a.build_request(request)
    assert native["messages"][1]["content"][0]["signature"] == "signed"
    assert native["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "c", "content": "sunny", "is_error": False}
    ]
