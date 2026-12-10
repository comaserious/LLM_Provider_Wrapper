import asyncio
import contextlib
import json
import os
import time
import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import anyio
import httpx

from llm_provider_wrapper import ProviderConfig
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import LLMError
from llm_provider_wrapper.factory import build_adapter
from llm_provider_wrapper.stream import ResponseCompleted, TextDelta

from .catalog import api_key, base_url
from .sse import ObservedStream, parse_sse

SENSITIVE = {
    "authorization",
    "proxy-authorization",
    "x-api-key",
    "api-key",
    "x-goog-api-key",
    "cookie",
    "set-cookie",
    "api_key",
    "apikey",
    "access_token",
    "token",
    "secret",
    "password",
    "key",
    "anthropic-workspace-id",
}


class Redactor:
    def __init__(self):
        self.secrets = [
            value
            for key, value in os.environ.items()
            if (key.endswith("_API_KEY") or key in {"ANTHROPIC_AUTH_TOKEN"}) and value
        ]

    def clean(self, value):
        if isinstance(value, dict):
            return {
                str(k): "[REDACTED]"
                if str(k).lower() in SENSITIVE and not isinstance(v, (dict, list))
                else self.clean(v)
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self.clean(v) for v in value]
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, "[REDACTED]")
        return value

    def url(self, value):
        parts = urlsplit(str(value))
        query = urlencode(
            [
                (k, "[REDACTED]" if k.lower() in SENSITIVE else v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
            ]
        )
        return self.clean(urlunsplit((parts.scheme, parts.netloc, parts.path, query, "")))


class Trace:
    def __init__(self, emit=None):
        self.emit = emit
        self.redactor = Redactor()
        self.exchanges = []

    async def request(self, request):
        try:
            body = json.loads(request.content)
        except ValueError:
            body = request.content.decode(errors="replace")
        self.exchanges.append(
            {
                "request": {
                    "method": request.method,
                    "url": self.redactor.url(request.url),
                    "headers": self.redactor.clean(dict(request.headers)),
                    "body": self.redactor.clean(body),
                },
                "response": None,
            }
        )

        if self.emit:
            await self.emit(
                "native_request",
                {
                    "exchange_index": len(self.exchanges) - 1,
                    "request": self.exchanges[-1]["request"],
                },
            )

    async def response(self, response):
        index = len(self.exchanges) - 1
        data = {
            "status_code": response.status_code,
            "headers": self.redactor.clean(dict(response.headers)),
        }
        self.exchanges[index]["response"] = data
        if "text/event-stream" in response.headers.get("content-type", ""):
            data["events"] = []
            if self.emit:
                await self.emit("native_response", {"exchange_index": index, "response": data})

            async def observe(event):
                safe = self.redactor.clean(event)
                data["events"].append(safe)
                if self.emit:
                    await self.emit("native_event", {"exchange_index": index, "event": safe})

            if response.is_stream_consumed:
                # Buffered/custom transports can already have populated _content.
                for event in parse_sse(response.content.decode(errors="replace")):
                    await observe(event)
            else:
                response.stream = ObservedStream(
                    response.stream, observe, response.headers.get("content-encoding", "identity")
                )
        else:
            raw = await response.aread()
            text = raw.decode(errors="replace")
            try:
                body = json.loads(text)
            except ValueError:
                body = text
            data["body"] = self.redactor.clean(body)
            if self.emit:
                await self.emit("native_response", {"exchange_index": index, "response": data})


async def execute(body, *, transport=None, emit=None):
    trace = Trace(emit)
    start = time.monotonic()
    request = body.request
    if request.max_output_tokens is None:
        request = request.model_copy(update={"max_output_tokens": 1024})
    report = {
        "id": uuid.uuid4().hex,
        "provider": body.provider,
        "model": body.model,
        "transport": body.transport,
        "common_request": trace.redactor.clean(request.model_dump(mode="json", exclude_none=True)),
        "exchanges": trace.exchanges,
        "common_response": None,
        "common_events": [],
        "error": None,
        "status": "error",
        "first_text_ms": None,
    }
    if emit:
        await emit("run_started", report)
    try:
        config = ProviderConfig(
            provider=body.provider,
            model=body.model,
            transport=body.transport,
            base_url=base_url(body.provider),
            api_key=api_key(body.provider),
            timeout_seconds=60,
        )
        async with httpx.AsyncClient(
            transport=transport,
            timeout=60,
            headers={"Accept-Encoding": "identity"},
            event_hooks={"request": [trace.request], "response": [trace.response]},
        ) as http:
            async with LLMClient(build_adapter(config, http_client=http)) as client:
                if body.stream:
                    response = None
                    async with client.stream(request) as events:
                        async for event in events:
                            safe = trace.redactor.clean(event.model_dump(mode="json"))
                            report["common_events"].append(safe)
                            if (
                                isinstance(event, TextDelta)
                                and event.text
                                and report["first_text_ms"] is None
                            ):
                                report["first_text_ms"] = round((time.monotonic() - start) * 1000)
                            if emit:
                                await emit("common_event", safe)
                            if isinstance(event, ResponseCompleted):
                                response = event.response
                    if response is None:
                        raise RuntimeError("Missing completion")
                else:
                    response = await client.generate(request)
        report["common_response"] = trace.redactor.clean(
            {
                **response.model_dump(mode="json"),
                "text": response.text,
                "tool_calls": [call.model_dump(mode="json") for call in response.tool_calls],
            }
        )
        report["status"] = "completed"
    except LLMError as error:
        report["error"] = trace.redactor.clean(
            {
                "type": type(error).__name__,
                "message": str(error),
                "code": error.code,
                "status_code": error.status_code,
                "attempts": [x.model_dump(mode="json") for x in error.attempts],
            }
        )
    except Exception:
        report["error"] = {
            "type": "playground_error",
            "message": "실행 중 오류가 발생했습니다. 실제 응답 패널을 확인하세요.",
        }
    report["duration_ms"] = round((time.monotonic() - start) * 1000)
    if emit:
        await emit("run_finished", report)
    return report


async def stream_execute(body, *, transport=None):
    """A bounded producer is cancelled and awaited when the browser disconnects."""
    queue = asyncio.Queue(maxsize=64)
    start = time.monotonic()
    sequence = 0

    async def emit(kind, data):
        nonlocal sequence
        sequence += 1
        # Snapshot now: the report continues to mutate while the consumer drains.
        await queue.put(
            {
                "seq": sequence,
                "type": kind,
                "elapsed_ms": round((time.monotonic() - start) * 1000),
                "data": json.loads(json.dumps(data, ensure_ascii=False)),
            }
        )

    async def produce():
        await execute(body.model_copy(update={"stream": True}), transport=transport, emit=emit)

    producer = asyncio.create_task(produce())
    try:
        while True:
            event = await queue.get()
            yield event
            if event["type"] == "run_finished":
                break
    finally:
        producer.cancel()
        # Starlette disconnect cancels the response scope too; shield cleanup only.
        with anyio.CancelScope(shield=True):
            with contextlib.suppress(asyncio.CancelledError):
                await producer
