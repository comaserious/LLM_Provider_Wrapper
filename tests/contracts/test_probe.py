
from tests.helpers.probe import run_probe
from tests.helpers.profiles import TestProfile
from tests.helpers.reporting import sanitize


def profile():
    return TestProfile(
        id="fake",
        provider="local",
        model="synthetic-model",
        transport="openai_chat",
        base_url="http://localhost/v1",
        capabilities={"text": "supported", "tools": "supported", "stream": "supported"},
        scenarios=["text"],
        limits={"max_attempts": 1, "max_output_tokens": 128, "timeout_seconds": 1},
    )


async def test_probe_requires_explicit_live_flag():
    report = await run_probe(profile(), ["text"])
    assert report.mode == "replay" and report.usage_origin == "fixture"
    assert (
        report.results["text"].status == "not_run"
    )  # No native fake fixture; no fallback network.


async def test_probe_missing_credentials_reports_not_run():
    p = profile().model_copy(update={"provider": "openai", "api_key_env": "MISSING_TEST_KEY"})
    report = await run_probe(p, ["text"], mode="live")
    assert report.results["text"].status == "not_run"
    assert report.usage.attempt_count == 0


async def test_probe_limits_calls_without_cloud_fallback():
    from llm_provider_wrapper.client import LLMClient
    from tests.helpers.fake_adapter import FakeAdapter, reply

    async def unused():
        pass

    def factory(config, *, on_attempt):
        return LLMClient(FakeAdapter([reply("ok", 2, 3)], config=config), on_attempt=on_attempt)

    report = await run_probe(
        profile(), ["text", "conversation"], mode="local", client_factory=factory
    )
    assert report.results["text"].status == "passed"
    assert report.results["conversation"].status == "not_run"
    assert report.usage.attempt_count == 1 and report.usage.totals.total_tokens == 5


def test_capture_removes_auth_and_identifiers():
    value = sanitize(
        {
            "Authorization": "secret",
            "nested": {"api_key": "secret", "account_id": "123"},
            "tool_calls": [{"id": "keep-call-id"}],
        }
    )
    assert value["Authorization"] == "[redacted]"
    assert value["nested"]["account_id"] == "[redacted]"
    assert value["tool_calls"][0]["id"] == "keep-call-id"
