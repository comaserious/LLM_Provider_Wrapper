import asyncio

import pytest

from llm_provider_wrapper import GenerateRequest, Message, TextBlock, UsageAccumulator
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.config import ProviderConfig, RetryPolicy
from llm_provider_wrapper.errors import InvalidRequestError, RateLimitError
from llm_provider_wrapper.stream import ResponseCompleted, TextDelta
from tests.helpers.fake_adapter import FakeAdapter, reply


def request(run_id="r"):
    return GenerateRequest(
        messages=[Message(role="user", content=[TextBlock(text="hi")])], run_id=run_id
    )


async def test_generate_returns_common_response():
    a = FakeAdapter([reply("ok", 10, 5)])
    async with LLMClient(a) as client:
        r = await client.generate(request())
    assert r.text == "ok" and r.attempts[0].usage.total_tokens == 15
    assert a.close_count == 1


async def test_same_request_for_generate_and_stream():
    a = FakeAdapter([reply("ok")])
    client = LLMClient(a)
    r = request()
    await client.generate(r)
    async with client.stream(r) as stream:
        events = [e async for e in stream]
    assert a.requests == [r, r]
    assert isinstance(events[-1], ResponseCompleted)
    assert events[-1].response.text == "ok"


async def test_stream_break_and_cancellation_close_once():
    a = FakeAdapter([reply("ok")])
    async with LLMClient(a).stream(request()) as stream:
        async for event in stream:
            if isinstance(event, TextDelta):
                break
    assert a.stream_closed == 1
    assert stream.attempts[0].status == "cancelled"


async def test_usage_callback_failure_preserves_response():
    async def broken(record):
        raise RuntimeError("SECRET")

    r = await LLMClient(FakeAdapter([reply("yes")]), on_attempt=broken).generate(request())
    assert r.text == "yes" and r.diagnostics == ("usage_recording_failed",)
    assert r.attempts[0].recording_status == "failed"


async def test_retry_records_each_attempt():
    a = FakeAdapter([RateLimitError(status_code=429), reply("yes", 2, 3)])
    r = await LLMClient(a, retry=RetryPolicy(max_attempts=2, backoff_seconds=0)).generate(request())
    assert len(r.attempts) == 2
    ledger = UsageAccumulator()
    for attempt in r.attempts:
        ledger.record(attempt)
        ledger.record(attempt)
    summary = ledger.summary()
    assert summary.attempt_count == 2 and summary.unknown_usage_attempt_count == 1
    assert summary.totals.total_tokens == 5 and summary.completeness == "partial"


async def test_concurrent_runs_keep_usage_separate():
    ledger = UsageAccumulator()

    async def collect(record):
        ledger.record(record)

    client = LLMClient(FakeAdapter([reply("x", 1, 2)]), on_attempt=collect)
    await asyncio.gather(client.generate(request("a")), client.generate(request("b")))
    assert ledger.summary(run_id="a").totals.total_tokens == 3
    assert ledger.summary(run_id="b").attempt_count == 1


async def test_rejects_foreign_endpoint_state():
    from llm_provider_wrapper.adapters.base import attach_state

    msg = reply("a").message
    attach_state(msg, ProviderConfig(provider="local", model="m", base_url="http://one/v1"), {})
    a = FakeAdapter([reply("x")])
    r = GenerateRequest(messages=[msg, Message(role="user", content=[TextBlock(text="next")])])
    with pytest.raises(InvalidRequestError):
        await LLMClient(a).generate(r)
    assert a.requests == []
