"""True delivery/cleanup checks use gated streams, never wall-clock guesses."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from examples.playground.app import RunInput, create_app
from examples.playground.trace import stream_execute


def body(**kwargs):
    return RunInput(
        provider="openai",
        model="gpt-5.4-mini",
        stream=True,
        request={
            "messages": [{"role": "user", "content": [{"type": "text", "text": "hello"}]}],
            "max_output_tokens": 64,
        },
        **kwargs,
    )


def fixtures(provider="openai"):
    return json.loads(Path(f"tests/fixtures/providers/{provider}/stream.json").read_text())[
        "native_responses"
    ][0]["events"]


def wire(events):
    return "".join(
        (f"event: {e['event']}\n" if e.get("event") else "")
        + "data: "
        + (json.dumps(e["data"], ensure_ascii=False) if e["data"] != "[DONE]" else "[DONE]")
        + "\n\n"
        for e in events
    ).encode()


class GatedStream(httpx.AsyncByteStream):
    def __init__(self, first, tail):
        self.first, self.tail = first, tail
        self.release = asyncio.Event()
        self.closed = asyncio.Event()

    async def __aiter__(self):
        yield self.first
        await self.release.wait()
        yield self.tail

    async def aclose(self):
        self.closed.set()


async def test_first_text_arrives_before_provider_completion_and_close_cancels_upstream(
    monkeypatch,
):
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-key")
    events = fixtures()
    stream = GatedStream(wire(events[:1]), wire(events[1:]))
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            stream=stream,
            headers={"content-type": "text/event-stream", "set-cookie": "private-cookie"},
        )
    )
    source = stream_execute(body(), transport=transport)
    observed = []
    try:
        async with asyncio.timeout(2):
            async for event in source:
                observed.append(event)
                if event["type"] == "common_event" and event["data"]["type"] == "text_delta":
                    assert event["data"]["text"] == "hello"
                    break
        assert not stream.release.is_set()
        assert not any(e["type"] == "run_finished" for e in observed)
        assert any(e["type"] == "native_request" for e in observed)
        assert any(e["type"] == "native_event" for e in observed)
        assert "private-test-key" not in json.dumps(observed)
        assert "private-cookie" not in json.dumps(observed)
    finally:
        await source.aclose()
    await asyncio.wait_for(stream.closed.wait(), 1)


@pytest.mark.parametrize(
    "provider,model,transport,fixture",
    [
        ("openai", "gpt-5.4-mini", "openai_responses", "openai"),
        ("openai", "gpt-5.4-mini", "openai_chat", "local-generic"),
        ("anthropic", "claude-haiku-5-5", "anthropic_messages", "anthropic"),
        ("gemini", "gemini-3.1-flash-lite", "gemini_native", "gemini"),
    ],
)
async def test_live_sse_route_all_sdk_transports(monkeypatch, provider, model, transport, fixture):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    upstream = httpx.MockTransport(
        lambda req: httpx.Response(
            200, content=wire(fixtures(fixture)), headers={"content-type": "text/event-stream"}
        )
    )
    app = create_app(transport=upstream)
    payload = body().model_dump(mode="json") | {
        "provider": provider,
        "model": model,
        "transport": transport,
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        result = await client.post("/api/run/stream", json=payload)
    assert result.status_code == 200 and result.headers["content-type"].startswith(
        "text/event-stream"
    )
    events = [
        json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")
    ]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert [e["elapsed_ms"] for e in events] == sorted(e["elapsed_ms"] for e in events)
    final = events[-1]
    assert final["type"] == "run_finished" and final["data"]["status"] == "completed"
    assert final["data"]["common_response"]["usage"]["total_tokens"] == (
        65 if provider == "anthropic" else 28
    )
    assert final["data"]["common_events"][-1]["type"] == "response_completed"
    assert final["data"]["exchanges"][0]["response"]["events"]
    assert result.headers["x-accel-buffering"] == "no"


async def test_live_preflight_error_has_no_fabricated_http_and_origin_is_guarded(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    source = stream_execute(
        body().model_copy(
            update={"request": body().request.model_copy(update={"temperature": 0.2})}
        ),
        transport=httpx.MockTransport(lambda req: pytest.fail("must not send")),
    )
    events = [e async for e in source]
    assert events[-1]["data"]["status"] == "error"
    assert events[-1]["data"]["exchanges"] == []
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver"
    ) as client:
        result = await client.post(
            "/api/run/stream",
            json=body().model_dump(mode="json"),
            headers={"origin": "https://foreign.test"},
        )
    assert result.status_code == 403


async def test_browser_disconnect_cancels_server_task_and_closes_native_response(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-key")
    events = fixtures()
    upstream = GatedStream(wire(events[:1]), wire(events[1:]))
    app = create_app(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, stream=upstream, headers={"content-type": "text/event-stream"}
            )
        )
    )
    disconnect = asyncio.Event()
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {
                "type": "http.request",
                "body": body().model_dump_json().encode(),
                "more_body": False,
            }
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body" and b'"type": "text_delta"' in message.get(
            "body", b""
        ):
            disconnect.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/run/stream",
        "raw_path": b"/api/run/stream",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 123),
    }
    async with asyncio.timeout(2):
        await app(scope, receive, send)
    assert disconnect.is_set() and upstream.closed.is_set()
    assert not upstream.release.is_set()


def test_native_sse_capture_handles_split_unicode_crlf_and_multiline_json():
    from examples.playground.sse import SSECapture

    capture = SSECapture()
    data = ': heartbeat\r\nevent: message\r\ndata: {"text":\r\ndata: "한글"}\r\n\r\ndata: [DONE]\r\n\r\n'.encode()
    observed = []
    for byte in data:
        observed.extend(capture.feed(bytes([byte])))
    observed.extend(capture.feed(b"", final=True))
    assert observed == [
        {"event": "message", "data": {"text": "한글"}},
        {"event": None, "data": "[DONE]"},
    ]


async def test_midstream_failure_preserves_partial_trace_and_usage(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private-test-key")
    events = fixtures("anthropic")

    class Broken(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield wire(events[:3])
            raise httpx.ReadError("private-test-key upstream failure")

        async def aclose(self):
            self.closed = True

    upstream = Broken()
    req = body().model_copy(
        update={
            "provider": "anthropic",
            "model": "claude-haiku-5-5",
            "transport": "anthropic_messages",
        }
    )
    result = [
        e
        async for e in stream_execute(
            req,
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, stream=upstream, headers={"content-type": "text/event-stream"}
                )
            ),
        )
    ]
    final = result[-1]["data"]
    assert final["status"] == "error" and final["common_response"] is None
    assert any(e["type"] == "text_delta" for e in final["common_events"])
    assert final["error"]["attempts"][0]["usage"]["completeness"] == "partial"
    assert upstream.closed and "private-test-key" not in json.dumps(result)


async def test_compressed_native_stream_is_captured_without_delaying_first_delta(monkeypatch):
    import zlib

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    events = fixtures()
    gzip = zlib.compressobj(wbits=31)
    first = gzip.compress(wire(events[:1])) + gzip.flush(zlib.Z_SYNC_FLUSH)
    tail = gzip.compress(wire(events[1:])) + gzip.flush()
    upstream = GatedStream(first, tail)
    source = stream_execute(
        body(),
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                stream=upstream,
                headers={"content-type": "text/event-stream", "content-encoding": "gzip"},
            )
        ),
    )
    observed = []
    try:
        async with asyncio.timeout(2):
            async for event in source:
                observed.append(event)
                if event["type"] == "common_event" and event["data"]["type"] == "text_delta":
                    break
        assert any(
            e["type"] == "native_event"
            and e["data"]["event"]["data"]["type"] == "response.output_text.delta"
            for e in observed
        )
    finally:
        await source.aclose()
    assert upstream.closed.is_set()
