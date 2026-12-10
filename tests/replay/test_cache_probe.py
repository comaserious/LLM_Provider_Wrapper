from types import SimpleNamespace

import pytest

from llm_provider_wrapper import ProviderConfig, TokenUsage
from tools.cache_probe import build_request, parser, probe


class FakeClient:
    def __init__(self, counts):
        self.counts = iter(counts)
        self.calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def generate(self, request):
        self.calls += 1
        return SimpleNamespace(
            usage=TokenUsage(
                input_tokens=2048,
                output_tokens=2,
                cache_read_tokens=next(self.counts),
                source="reported",
            ),
            request_id="id",
            finish_reason="stop",
        )


@pytest.mark.parametrize(
    "reads,status,calls",
    [
        ([0, 1024, 0], "verified", 2),
        ([0, 0, 0], "not_observed", 3),
        ([None, None, None], "unreported", 3),
    ],
)
async def test_bounded_probe_never_infers_a_hit_from_auto(reads, status, calls):
    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini")
    client = FakeClient(reads)
    report = await probe(
        cfg,
        build_request(cfg, rows=100, namespace="test"),
        calls=3,
        client_factory=lambda c: client,
    )
    assert report["status"] == status and client.calls == calls
    assert "Stable agent" not in str(report)
    assert report["request_sha256"]


def test_cli_limits_and_explicit_live_opt_in():
    for args in (
        [],
        ["--provider", "openai", "--calls", "4"],
        ["--provider", "openai", "--max-output-tokens", "10000"],
    ):
        with pytest.raises(SystemExit):
            parser().parse_args(args)


async def test_first_call_hit_still_checks_repeated_request():
    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini")
    client = FakeClient([128, 1024])
    report = await probe(
        cfg, build_request(cfg, namespace="repeat"), calls=2, client_factory=lambda c: client
    )
    assert client.calls == 2 and report["status"] == "verified"
    assert report["calls"][1]["usage"]["cache_read_tokens"] == 1024
