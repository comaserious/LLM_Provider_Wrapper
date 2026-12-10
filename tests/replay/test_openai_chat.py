import pytest

from llm_provider_wrapper import ProviderConfig
from llm_provider_wrapper.factory import create_client
from tests.helpers.replay import run_replay


@pytest.mark.parametrize("profile", ["local-generic", "ollama", "vllm", "lmstudio"])
async def test_native_request_and_response(profile):
    result = await run_replay(profile, "text")
    assert result.request_matches
    assert result.response.text == "hello"
    assert result.response.usage.total_tokens == 28
    assert result.response.usage.reasoning_tokens == 3


async def test_interleaved_tools_and_usage_only_tail():
    r = await run_replay("local-generic", "stream", stream=True)
    assert r.request_matches
    assert r.response.tool_calls[0].arguments == {"city": "Seoul"}
    assert r.response.tool_calls[1].arguments == {"n": 2}
    assert r.response.usage.total_tokens == 28


def test_missing_local_url_fails_before_send():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ProviderConfig(provider="local", model="m")


def test_factory_preserves_local_identity():
    c = create_client(
        ProviderConfig(provider="local", model="m", base_url="http://localhost:11434/v1")
    )
    assert c.adapter.config.provider == "local"
    assert str(c.adapter.sdk.base_url) == "http://localhost:11434/v1/"
