import pytest
from pydantic import ValidationError

from llm_provider_wrapper import (
    GenerateRequest,
    GenerateResponse,
    Message,
    TextBlock,
    TokenUsage,
    ToolCallBlock,
    ToolResultBlock,
)


def test_missing_usage_is_not_zero():
    u = TokenUsage()
    assert u.input_tokens is None and u.total_tokens is None
    assert u.source == "unavailable"


def test_zero_usage_is_preserved():
    u = TokenUsage(
        input_tokens=0, output_tokens=0, total_tokens=0, source="reported", completeness="complete"
    )
    assert u.total_tokens == 0 and u.completeness == "complete"


def test_message_roundtrip_preserves_blocks():
    msg = Message(
        role="assistant",
        content=[
            TextBlock(text="checking"),
            ToolCallBlock(id="c1", name="weather", arguments_json='{"city":"Seoul"}'),
        ],
    )
    restored = Message.model_validate_json(msg.model_dump_json())
    assert restored == msg
    assert restored.content[1].arguments == {"city": "Seoul"}


def test_unknown_input_is_rejected():
    with pytest.raises(ValidationError):
        GenerateRequest(messages=[], native_sdk_option=True)
    with pytest.raises(ValidationError):
        Message(role="user", content=[{"type": "image", "url": "x"}])
    with pytest.raises(ValidationError):
        Message(role="user", content=[ToolResultBlock(tool_call_id="c", content="x")])


def test_request_defaults_are_isolated():
    a = GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="a")])])
    b = GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="b")])])
    a.provider_options["x"] = 1
    assert b.provider_options == {}


def test_response_text_uses_text_blocks_only():
    r = GenerateResponse(
        provider="local",
        model="m",
        message=Message(
            role="assistant",
            content=[
                TextBlock(text="one"),
                ToolCallBlock(id="c", name="f", arguments_json="{"),
                TextBlock(text="two"),
            ],
        ),
    )
    assert r.text == "onetwo"
    assert r.tool_calls[0].arguments is None
    assert r.tool_calls[0].parse_error is not None


def test_tool_result_must_reference_pending_call():
    with pytest.raises(ValidationError):
        GenerateRequest(
            messages=[
                Message(role="tool", content=[ToolResultBlock(tool_call_id="missing", content="x")])
            ]
        )


def test_invalid_generation_options():
    for opts in ({"max_output_tokens": 0}, {"temperature": float("nan")}, {"top_p": 2}):
        with pytest.raises(ValidationError):
            GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="x")])], **opts)
