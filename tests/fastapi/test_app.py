import json

import httpx

from examples.fastapi_app.app import create_app, event_stream
from llm_provider_wrapper.client import LLMClient
from tests.contracts.test_client import request
from tests.helpers.fake_adapter import FakeAdapter, reply


async def test_json_and_sse_use_same_input_and_hide_native_state():
    from llm_provider_wrapper.adapters.base import attach_state

    a = FakeAdapter([reply("안녕\nhello", 2, 3)])
    attach_state(
        a.responses[0].message, a.config, {"message": {"role": "assistant", "content": "secret"}}
    )
    app = create_app(lambda: LLMClient(a))
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c,
    ):
        r = await c.post("/chat", json=body)
        assert r.status_code == 200 and r.json()["text"] == "안녕\nhello"
        assert "provider_state" not in r.text
        s = await c.post("/chat/stream", json=body)
        completed = [
            json.loads(line[6:]) for line in s.text.splitlines() if line.startswith("data: ")
        ][-1]
        assert completed["response"]["text"] == "안녕\nhello"
        assert "provider_state" not in s.text
        invalid = await c.post("/chat", json={**body, "base_url": "https://bad.example"})
        assert invalid.status_code == 422
    assert a.close_count == 1
    assert a.requests[0].messages == a.requests[1].messages


async def test_disconnect_closes_provider_stream():
    a = FakeAdapter([reply("hi")])
    source = event_stream(LLMClient(a), request())
    await anext(source)
    await anext(source)
    await source.aclose()
    assert a.stream_closed == 1


async def test_midstream_error_is_safe_sse_event():
    from llm_provider_wrapper.errors import LLMError

    a = FakeAdapter([LLMError("SECRET")])
    wire = "".join([x async for x in event_stream(LLMClient(a), request())])
    assert "provider_error" in wire and "SECRET" not in wire


async def test_tool_example_aggregates_both_calls():
    from examples.tool_roundtrip import run_tool_roundtrip
    from llm_provider_wrapper import Message, ToolCallBlock

    first = reply("", 10, 5)
    first.message = Message(
        role="assistant",
        content=[ToolCallBlock(id="c", name="weather", arguments_json='{"city":"Seoul"}')],
    )
    response, usage = await run_tool_roundtrip(
        LLMClient(FakeAdapter([first, reply("sunny", 20, 8)])), request()
    )
    assert response.text == "sunny"
    assert usage.attempt_count == 2 and usage.totals.total_tokens == 43
