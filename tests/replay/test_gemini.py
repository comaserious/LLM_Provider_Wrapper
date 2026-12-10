from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    TextBlock,
    ToolResultBlock,
)
from tests.helpers.replay import run_replay


async def test_gemini_native_request_and_usage():
    r = await run_replay("gemini", "text")
    assert r.request_matches and r.response.text == "hello"
    assert r.response.usage.input_tokens == 20
    assert r.response.usage.output_tokens == 8
    assert r.response.usage.total_tokens == 28
    assert r.response.usage.reasoning_tokens == 3


async def test_stream_uses_same_common_contract():
    r = await run_replay("gemini", "stream", stream=True)
    assert r.request_matches and r.response.text == "hello"
    assert r.response.usage.total_tokens == 28


def test_signature_survives_serialized_tool_roundtrip():
    from llm_provider_wrapper.adapters.gemini_native import GeminiNativeAdapter
    from llm_provider_wrapper.profiles.base import ProviderProfile

    a = GeminiNativeAdapter(
        ProviderConfig(provider="gemini", model="m", api_key="test"), ProviderProfile("gemini")
    )
    raw = {
        "candidates": [
            {
                "content": {
                    "role": "model",
                    "parts": [
                        {
                            "function_call": {"name": "weather", "args": {"city": "Seoul"}},
                            "thought_signature": "c2ln",
                        }
                    ],
                },
                "finish_reason": "STOP",
            }
        ]
    }
    response = a.normalize(raw)
    msg = Message.model_validate_json(response.message.model_dump_json())
    call = msg.content[0]
    request = GenerateRequest(
        messages=[
            Message(role="user", content=[TextBlock(text="hi")]),
            msg,
            Message(role="tool", content=[ToolResultBlock(tool_call_id=call.id, content="sunny")]),
        ]
    )
    native = a.build_request(request)
    assert native["contents"][1]["parts"][0]["thought_signature"] == "c2ln"
    assert native["contents"][2]["parts"][0]["function_response"]["name"] == "weather"
    assert native["config"]["automatic_function_calling"] == {"disable": True}


async def test_streamed_tool_id_preserves_original_id_absence():
    from llm_provider_wrapper.stream import ToolCallDelta

    r = await run_replay("gemini", "tool_stream", stream=True)
    assert r.response.tool_calls[0].id == next(
        e.id for e in r.events if isinstance(e, ToolCallDelta)
    )
    part = r.response.continuation.payload["content"]["parts"][0]
    assert "id" not in part["function_call"]
