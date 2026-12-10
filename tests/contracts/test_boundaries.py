import asyncio

import pytest

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ProviderConfig,
    ToolChoice,
    ToolDefinition,
)
from llm_provider_wrapper.adapters.base import attach_state
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.config import RetryPolicy
from llm_provider_wrapper.errors import (
    InvalidRequestError,
    LLMTimeoutError,
    RateLimitError,
    UnsupportedFeatureError,
)
from llm_provider_wrapper.stream import LLMStream, ResponseStarted, TextDelta
from tests.contracts.test_client import request
from tests.helpers.fake_adapter import FakeAdapter, reply


async def test_rejects_modified_message_state():
    a = FakeAdapter([reply("yes")])
    m = reply("old").message
    attach_state(m, a.config, {})
    m.content[0].text = "changed"
    with pytest.raises(InvalidRequestError):
        await LLMClient(a).generate(GenerateRequest(messages=[m]))
    assert not a.requests


async def test_timeout_is_not_retried():
    a = FakeAdapter([LLMTimeoutError(), reply("wrong")])
    with pytest.raises(LLMTimeoutError) as error:
        await LLMClient(a, retry=RetryPolicy(max_attempts=2)).generate(request())
    assert len(a.requests) == 1 and len(error.value.attempts) == 1


async def test_partial_stream_is_never_retried():
    class Broken(FakeAdapter):
        def stream(self, req):
            async def events():
                self.requests.append(req)
                yield ResponseStarted()
                yield TextDelta(text="partial")
                raise RateLimitError()

            return LLMStream(events())

    a = Broken([])
    source = LLMClient(a, retry=RetryPolicy(max_attempts=2)).stream(request())
    with pytest.raises(RateLimitError):
        async with source:
            async for _ in source:
                pass
    assert len(a.requests) == 1 and source.attempts[0].status == "failed"


async def test_callback_timeout_does_not_leak_stream():
    cancelled = asyncio.Event()

    async def callback(_):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    cfg = ProviderConfig(
        provider="local",
        model="m",
        base_url="http://localhost/v1",
        usage_callback_timeout_seconds=0.01,
    )
    a = FakeAdapter([reply("x")], config=cfg)
    async with LLMClient(a, on_attempt=callback).stream(request()) as source:
        events = [e async for e in source]
    assert cancelled.is_set() and a.stream_closed == 1
    assert events[-1].response.diagnostics == ("usage_recording_failed",)


async def test_unknown_tool_support_requires_override():
    from llm_provider_wrapper.factory import build_adapter

    cfg = ProviderConfig(provider="local", model="m", base_url="http://localhost/v1")
    async with LLMClient(build_adapter(cfg)) as c:
        with pytest.raises(UnsupportedFeatureError):
            await c.generate(
                GenerateRequest(
                    messages=request().messages,
                    tools=[ToolDefinition(name="weather", parameters={"type": "object"})],
                )
            )


async def test_agent_forced_first_tool_allows_final_answer():
    from examples.tool_roundtrip import run_tool_roundtrip
    from llm_provider_wrapper import ToolCallBlock

    first = reply("")
    first.message = Message(
        role="assistant",
        content=[ToolCallBlock(id="c", name="weather", arguments_json='{"city":"Seoul"}')],
    )
    a = FakeAdapter([first, reply("sunny")])
    req = request().model_copy(
        update={
            "tools": [ToolDefinition(name="weather", parameters={"type": "object"})],
            "tool_choice": ToolChoice(mode="required"),
        }
    )
    await run_tool_roundtrip(LLMClient(a), req)
    assert a.requests[1].tool_choice.mode == "auto"
