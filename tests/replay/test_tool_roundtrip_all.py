import json
from pathlib import Path

import httpx
import pytest

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    TextBlock,
    ToolChoice,
    ToolDefinition,
    ToolResultBlock,
)
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.factory import build_adapter


@pytest.mark.parametrize("provider", ["openai", "grok", "anthropic", "gemini", "deepseek", "kimi"])
async def test_common_tool_input_and_followup_cross_sdk(provider):
    seen = []
    base = json.loads(Path(f"tests/fixtures/providers/{provider}/text.json").read_text())[
        "native_responses"
    ][0]["body"]

    async def handler(req):
        seen.append(json.loads(req.content))
        raw = json.loads(json.dumps(base))
        if len(seen) == 1:
            if provider in {"openai", "grok"}:
                raw["output"] = [
                    {
                        "type": "function_call",
                        "id": "fc",
                        "call_id": "c",
                        "name": "weather",
                        "arguments": '{"city":"Seoul"}',
                    }
                ]
            elif provider == "anthropic":
                raw["content"] = [
                    {"type": "tool_use", "id": "c", "name": "weather", "input": {"city": "Seoul"}}
                ]
                raw["stop_reason"] = "tool_use"
            elif provider == "gemini":
                raw["candidates"][0]["content"]["parts"] = [
                    {
                        "functionCall": {"name": "weather", "args": {"city": "Seoul"}},
                        "thoughtSignature": "c2ln",
                    }
                ]
            else:
                raw["choices"][0]["message"] = {
                    "role": "assistant",
                    "content": None,
                    "reasoning_content": "opaque",
                    "tool_calls": [
                        {
                            "type": "function",
                            "id": "c",
                            "function": {"name": "weather", "arguments": '{"city":"Seoul"}'},
                        }
                    ],
                }
                raw["choices"][0]["finish_reason"] = "tool_calls"
        return httpx.Response(200, json=raw)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cfg = ProviderConfig(
            provider=provider, model="m", api_key="test", capabilities={"tools": "supported"}
        )
        async with LLMClient(build_adapter(cfg, http_client=http)) as c:
            request = GenerateRequest(
                system="system instruction",
                messages=[Message(role="user", content=[TextBlock(text="weather?")])],
                tools=[
                    ToolDefinition(
                        name="weather",
                        description="Weather",
                        parameters={
                            "type": "object",
                            "properties": {"city": {"type": "string"}},
                            "required": ["city"],
                        },
                    )
                ],
                tool_choice=ToolChoice(mode="named", name="weather"),
                max_output_tokens=128,
            )
            first = await c.generate(request)
            assert first.tool_calls[0].arguments == {"city": "Seoul"}
            restored = Message.model_validate_json(first.message.model_dump_json())
            follow = request.model_copy(
                update={
                    "tool_choice": ToolChoice(mode="auto"),
                    "messages": [
                        *request.messages,
                        restored,
                        Message(
                            role="tool",
                            content=[
                                ToolResultBlock(
                                    tool_call_id=first.tool_calls[0].id, content="sunny"
                                )
                            ],
                        ),
                    ],
                }
            )
            second = await c.generate(follow)
    assert second.text == "hello"
    if provider in {"openai", "grok"}:
        assert seen[0]["instructions"] == "system instruction" and seen[0]["tools"][0][
            "parameters"
        ]["required"] == ["city"]
        assert seen[1]["input"][-1] == {
            "type": "function_call_output",
            "call_id": "c",
            "output": "sunny",
        }
    elif provider == "anthropic":
        assert seen[0]["system"] == "system instruction" and seen[0]["tools"][0]["input_schema"][
            "required"
        ] == ["city"]
        assert seen[1]["messages"][-1]["content"][0]["tool_use_id"] == "c"
    elif provider == "gemini":
        assert seen[0]["systemInstruction"]["parts"][0]["text"] == "system instruction"
        assert seen[0]["tools"][0]["functionDeclarations"][0].get("parameters_json_schema", {}).get(
            "required"
        ) == ["city"], seen[0]["tools"]
        assert seen[1]["contents"][-1]["parts"][0]["functionResponse"]["name"] == "weather"
    else:
        assert seen[0]["messages"][0]["role"] == "system" and seen[0]["tools"][0]["function"][
            "parameters"
        ]["required"] == ["city"]
        assert seen[1]["messages"][-1]["tool_call_id"] == "c"


async def test_gemini_rate_limit_uses_common_error():
    from llm_provider_wrapper.errors import RateLimitError

    async def handler(req):
        return httpx.Response(
            429, json={"error": {"code": 429, "message": "SECRET", "status": "RESOURCE_EXHAUSTED"}}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(
            build_adapter(
                ProviderConfig(provider="gemini", model="m", api_key="test"), http_client=http
            )
        ) as c:
            with pytest.raises(RateLimitError) as error:
                await c.generate(
                    GenerateRequest(messages=[Message(role="user", content=[TextBlock(text="hi")])])
                )
            assert "SECRET" not in str(error.value)
