"""Prove native output-format mapping and local validation at the real SDK boundary."""

import copy
import json
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, ValidationError, field_validator

from llm_provider_wrapper import GenerateRequest, ProviderConfig
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import InvalidRequestError, UnsupportedFeatureError
from llm_provider_wrapper.factory import build_adapter

SCHEMA = {
    "type": "object",
    "properties": {"count": {"type": "integer"}},
    "required": ["count"],
    "additionalProperties": False,
}


def request(mode="json_schema", schema=None, **extra):
    return GenerateRequest(
        messages=[{"role": "user", "content": [{"type": "text", "text": "Return count 3."}]}],
        max_output_tokens=1024,
        output_format={
            "type": mode,
            "name": "counter",
            "json_schema": copy.deepcopy(schema or SCHEMA),
        },
        **extra,
    )


def native_response(provider, transport, text='{"count":3}', finish=None):
    fixture = provider if transport != "openai_chat" else "local-generic"
    raw = json.loads(Path(f"tests/fixtures/providers/{fixture}/text.json").read_text())[
        "native_responses"
    ][0]["body"]
    if transport == "openai_chat":
        raw["choices"][0]["message"]["content"] = text
        if finish:
            raw["choices"][0]["finish_reason"] = finish
    elif transport == "openai_responses":
        raw["output"][0]["content"][0]["text"] = text
        if finish:
            raw["status"] = "incomplete"
            raw["incomplete_details"] = {"reason": "max_output_tokens"}
    elif provider == "anthropic":
        raw["content"][0]["text"] = text
        if finish:
            raw["stop_reason"] = finish
    else:
        raw["candidates"][0]["content"]["parts"][0]["text"] = text
        if finish:
            raw["candidates"][0]["finishReason"] = finish
    return raw


@pytest.mark.parametrize(
    "provider,model,transport,mode",
    [
        ("openai", "gpt-5.4-mini", "openai_responses", "json_schema"),
        ("openai", "gpt-5.4-mini", "openai_chat", "json_schema"),
        ("grok", "grok-4.7", "openai_responses", "json_schema"),
        ("anthropic", "claude-haiku-5-5", "anthropic_messages", "json_schema"),
        ("gemini", "gemini-3.1-flash-lite", "gemini_native", "json_schema"),
        ("deepseek", "deepseek-flash", "openai_chat", "json_object"),
        ("kimi", "kimi-k3.1-pro", "openai_chat", "json_object"),
    ],
)
async def test_common_format_survives_sdk_wire_and_validates_result(
    provider, model, transport, mode
):
    seen = []

    async def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=native_response(provider, transport))

    cfg = ProviderConfig(provider=provider, model=model, transport=transport, api_key="test")
    req = request(mode)
    before = req.model_dump_json()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            result = await client.generate(req)
    assert result.structured_output.status == "valid"
    assert result.structured_output.data == {"count": 3}
    assert result.text == '{"count":3}' and result.usage.total_tokens == (
        65 if provider == "anthropic" else 28
    )
    assert req.model_dump_json() == before
    wire = seen[0]
    if transport == "openai_responses":
        assert wire["text"]["format"] == {
            "type": "json_schema",
            "name": "counter",
            "schema": SCHEMA,
            "strict": True,
        }
    elif transport == "openai_chat":
        assert wire["response_format"] == (
            {"type": "json_object"}
            if mode == "json_object"
            else {
                "type": "json_schema",
                "json_schema": {"name": "counter", "schema": SCHEMA, "strict": True},
            }
        )
        if mode == "json_object":
            assert (
                "JSON" in wire["messages"][0]["content"]
                and '"count"' in wire["messages"][0]["content"]
            )
    elif provider == "anthropic":
        assert wire["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    else:
        assert wire["generationConfig"]["responseMimeType"] == "application/json"
        assert wire["generationConfig"]["responseJsonSchema"] == SCHEMA


@pytest.mark.parametrize(
    "text,status,finish",
    [
        ('{"count":"3"}', "invalid", None),
        ('{"count":3,"extra":1}', "invalid", None),
        ('{"count":3,"count":4}', "invalid", None),
        ('{"count":NaN}', "invalid", None),
        ('{"count":', "invalid", None),
        ('{"count":3}', "incomplete", "length"),
    ],
)
async def test_invalid_or_incomplete_output_never_exposes_parsed_data_and_keeps_usage(
    text, status, finish
):
    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, json=native_response("openai", "openai_responses", text, finish)
            )
        )
    ) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            response = await client.generate(request())
    assert response.structured_output.status == status
    assert response.structured_output.data is None
    assert response.usage.total_tokens == 28 and len(response.attempts) == 1


async def test_refusal_is_not_a_schema_parse_failure():
    raw = native_response("openai", "openai_responses")
    raw["output"][0]["content"] = [{"type": "refusal", "refusal": "Unable"}]
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=raw))
    ) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test"),
                http_client=http,
            )
        ) as client:
            response = await client.generate(request())
    assert (
        response.structured_output.status == "refused" and response.structured_output.data is None
    )
    assert response.finish_reason == "blocked"


class Count(BaseModel):
    count: int
    note: str | None = None


async def test_pydantic_helper_generates_strict_schema_and_returns_typed_object():
    from llm_provider_wrapper import OutputFormat

    fmt = OutputFormat.from_pydantic(Count)
    assert fmt.json_schema["additionalProperties"] is False
    assert fmt.json_schema["required"] == ["count", "note"]
    seen = []

    async def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(
            200, json=native_response("openai", "openai_responses", '{"count":3,"note":null}')
        )

    req = GenerateRequest(
        messages=[{"role": "user", "content": [{"type": "text", "text": "Return count 3"}]}]
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test"),
                http_client=http,
            )
        ) as client:
            result = await client.generate_parsed(req, Count)
    assert isinstance(result.parsed, Count) and result.parsed.count == 3
    assert result.model_dump()["parsed"] == {"count": 3, "note": None}
    assert result.response.structured_output.status == "valid"
    assert req.output_format is None
    assert seen[0]["text"]["format"]["schema"]["required"] == ["count", "note"]


async def test_pydantic_custom_validator_failure_is_not_marked_valid():
    class Odd(BaseModel):
        count: int

        @field_validator("count")
        @classmethod
        def odd(cls, value):
            if value % 2 == 0:
                raise ValueError("private value should not appear")
            return value

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, json=native_response("openai", "openai_responses", '{"count":4}')
            )
        )
    ) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test"),
                http_client=http,
            )
        ) as client:
            result = await client.generate_parsed(
                GenerateRequest(
                    messages=[{"role": "user", "content": [{"type": "text", "text": "count"}]}]
                ),
                Odd,
            )
    assert result.parsed is None and result.response.structured_output.status == "invalid"
    assert "private value" not in str(result.response.structured_output.errors)
    assert result.response.usage.total_tokens == 28


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "banana"},
        {"type": "object", "properties": {"a": {"$ref": "https://untrusted.example/schema"}}},
        {"type": "object", "properties": {"a": {"$ref": "#"}}},
    ],
)
def test_malformed_external_or_recursive_schema_is_rejected_without_network(schema):
    with pytest.raises(ValidationError):
        request(schema=schema)


@pytest.mark.parametrize(
    "provider,model",
    [("kimi", "kimi-k3.1-pro"), ("deepseek", "deepseek-flash"), ("openai", "future-model")],
)
async def test_unverified_native_schema_support_is_rejected_before_network(provider, model):
    async with LLMClient(
        build_adapter(ProviderConfig(provider=provider, model=model, api_key="test"))
    ) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(request())


def test_native_output_conflict_is_rejected_without_losing_reasoning_fields():
    cfg = ProviderConfig(provider="anthropic", model="claude-haiku-5-5", api_key="test")
    adapter = build_adapter(cfg)
    body = adapter.build_request(request(reasoning={"effort": "low"}))
    assert body["extra_body"]["output_config"]["effort"] == "low"
    assert body["extra_body"]["output_config"]["format"]["schema"] == SCHEMA
    with pytest.raises(InvalidRequestError):
        adapter.build_request(
            request(
                provider_options={
                    "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}}
                }
            )
        )


@pytest.mark.parametrize("text,status", [('{"count":3}', "valid"), ('{"count":"3"}', "invalid")])
async def test_stream_validates_only_final_response_and_preserves_usage(text, status):
    raw = native_response("openai", "openai_responses", text)
    events = [
        {
            "type": "response.output_text.delta",
            "item_id": "msg",
            "output_index": 0,
            "content_index": 0,
            "delta": text,
        },
        {"type": "response.completed", "response": raw},
    ]

    def handler(req):
        body = json.loads(req.content)
        assert body["stream"] is True and body["text"]["format"]["strict"] is True
        return httpx.Response(
            200,
            text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events),
            headers={"content-type": "text/event-stream"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(provider="openai", model="gpt-5.4-mini", api_key="test"),
                http_client=http,
            )
        ) as client:
            async with client.stream(request()) as stream:
                values = [event async for event in stream]
    assert values[-1].type == "response_completed"
    assert values[-1].response.structured_output.status == status
    assert values[-1].response.usage.total_tokens == 28
    assert "".join(v.text for v in values if v.type == "text_delta") == text


@pytest.mark.parametrize("finish,expected", [("tool_calls", "tool_call"), ("length", "incomplete")])
async def test_tool_response_is_distinct_from_json_and_truncated_tool_response(finish, expected):
    raw = native_response("openai", "openai_chat")
    raw["choices"][0].update(
        message={
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "tool1",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": "{}"},
                }
            ],
        },
        finish_reason=finish,
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=raw))
    ) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(
                    provider="openai", model="gpt-5.4-mini", transport="openai_chat", api_key="test"
                ),
                http_client=http,
            )
        ) as client:
            response = await client.generate(request())
    assert response.structured_output.status == expected and response.structured_output.data is None


def test_literal_ref_key_in_data_schema_is_not_an_external_schema_reference():
    from llm_provider_wrapper import OutputFormat

    fmt = OutputFormat(
        json_schema={
            "type": "object",
            "properties": {"$ref": {"type": "string", "const": "https://example.test/data"}},
            "required": ["$ref"],
            "additionalProperties": False,
        }
    )
    assert "$ref" in fmt.json_schema["properties"]


def test_missing_required_and_open_native_objects_are_rejected_before_network():
    from llm_provider_wrapper import OutputFormat

    for schema in [
        {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "additionalProperties": False,
        },
        {"type": "object", "properties": {}},
    ]:
        with pytest.raises(ValidationError):
            OutputFormat(json_schema=schema)


async def test_chat_stream_refusal_is_preserved_as_refused_instead_of_invalid_json():
    chunks = [
        {
            "id": "refusal",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "gpt-5.4-mini",
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "refusal": "Cannot "},
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "refusal",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "gpt-5.4-mini",
            "choices": [{"index": 0, "delta": {"refusal": "comply"}, "finish_reason": "stop"}],
        },
        {
            "id": "refusal",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "gpt-5.4-mini",
            "choices": [],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        },
    ]
    wire = "".join("data: " + json.dumps(c) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, text=wire, headers={"content-type": "text/event-stream"}
            )
        )
    ) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(
                    provider="openai", model="gpt-5.4-mini", transport="openai_chat", api_key="test"
                ),
                http_client=http,
            )
        ) as client:
            async with client.stream(request()) as stream:
                events = [event async for event in stream]
    response = events[-1].response
    assert response.finish_reason == "blocked"
    assert (
        response.structured_output.status == "refused" and response.structured_output.data is None
    )
    assert response.usage.total_tokens == 14
    assert response.message.provider_state.payload["message"]["refusal"] == "Cannot comply"


def test_nonfinite_schema_values_are_not_accepted_as_json():
    from llm_provider_wrapper import OutputFormat

    with pytest.raises(ValidationError):
        OutputFormat(
            json_schema={
                "type": "object",
                "properties": {"n": {"type": "number", "enum": [float("nan")]}},
                "required": ["n"],
                "additionalProperties": False,
            }
        )
