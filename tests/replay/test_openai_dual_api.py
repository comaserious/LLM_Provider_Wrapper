import json

import httpx
import pytest

from llm_provider_wrapper import GenerateRequest, Message, ProviderConfig, TextBlock
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import UnsupportedFeatureError
from llm_provider_wrapper.factory import build_adapter


async def test_openai_chat_maps_limit_and_reasoning_effort():
    seen = []

    async def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "c",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-5.4-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    cfg = ProviderConfig(
        provider="openai", model="gpt-5.4-mini", transport="openai_chat", api_key="test"
    )
    req = GenerateRequest(
        messages=[Message(role="user", content=[TextBlock(text="hi")])],
        max_output_tokens=128,
        provider_options={"reasoning_effort": "low"},
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(build_adapter(cfg, http_client=http)) as client:
            result = await client.generate(req)
    assert seen[0]["max_completion_tokens"] == 128
    assert "max_tokens" not in seen[0]
    assert seen[0]["reasoning_effort"] == "low" and result.text == "OK"


async def test_openai_chat_applies_reasoning_model_sampling_validation():
    cfg = ProviderConfig(
        provider="openai", model="gpt-5.4-mini", transport="openai_chat", api_key="test"
    )
    async with LLMClient(build_adapter(cfg)) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(
                GenerateRequest(
                    messages=[Message(role="user", content=[TextBlock(text="hi")])], temperature=0.5
                )
            )
