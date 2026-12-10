import json
import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import httpx

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    TextBlock,
    ToolChoice,
    ToolResultBlock,
    UsageAccumulator,
)
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import LLMError, UnsupportedFeatureError
from llm_provider_wrapper.factory import build_adapter, create_client
from llm_provider_wrapper.stream import ResponseCompleted
from tests.helpers.replay import load_case, run_replay
from tests.helpers.reporting import ProbeReport, ScenarioResult, sanitize


class ProbeLimitReached(Exception):
    pass


async def run_probe(profile, scenarios, *, mode="replay", capture_dir=None, client_factory=None):
    ledger = UsageAccumulator()
    versions = {}
    for package in ("openai", "anthropic", "google-genai"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            pass
    report = ProbeReport(
        profile_id=profile.id,
        provider=profile.provider,
        model=profile.model,
        requested_model=profile.model,
        transport=profile.transport,
        mode=mode,
        usage_origin="fixture" if mode == "replay" else "api",
        versions=versions,
        usage=ledger.summary(),
    )
    if mode == "replay":
        for scenario in scenarios:
            try:
                case = load_case(profile.id, scenario)
                if not case.native_responses:
                    report.results[scenario] = ScenarioResult(
                        status="not_run", reason="native_fixture_unavailable"
                    )
                    continue
                r = await run_replay(profile.id, scenario, stream=scenario == "stream")
                if r.response.model not in report.observed_models:
                    report.observed_models.append(r.response.model)
                expected = case.common_response_expected
                good = r.request_matches and all(
                    getattr(r.response.usage, k, None) == v
                    if k.endswith("tokens")
                    else getattr(r.response, k, None) == v
                    for k, v in expected.items()
                )
                report.results[scenario] = ScenarioResult(
                    status="passed" if good else "failed",
                    reason=None if good else "request_or_response_mismatch",
                )
                for record in r.response.attempts:
                    ledger.record(record)
            except FileNotFoundError, ImportError:
                report.results[scenario] = ScenarioResult(
                    status="not_run", reason="native_fixture_unavailable"
                )
            except Exception:
                report.results[scenario] = ScenarioResult(status="failed", reason="replay_failed")
        report.usage = ledger.summary()
        return report
    reason = None
    if mode == "live" and (not profile.api_key_env or not os.getenv(profile.api_key_env)):
        reason = "credentials_unavailable"
    if mode == "local" and profile.provider != "local":
        reason = "local_mode_requires_local_profile"
    if profile.model == "m" and not os.getenv(profile.model_env or ""):
        reason = "explicit_real_model_required"
    if reason:
        report.results = {s: ScenarioResult(status="not_run", reason=reason) for s in scenarios}
        return report
    config = profile.config()
    report.model = config.model
    report.requested_model = config.model
    records = []

    async def on_attempt(record):
        ledger.record(record)

    async def capture_request(request):
        records.append({"request": sanitize(json.loads(request.content)), "response": None})

    async def capture_response(response):
        body = await response.aread()
        if "event-stream" in response.headers.get("content-type", ""):
            payload = []
            event = None
            for line in body.decode().splitlines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    value = line[5:].strip()
                    payload.append(
                        {"event": event, "data": value if value == "[DONE]" else json.loads(value)}
                    )
                    event = None
            records[-1]["response"] = {"events": sanitize(payload)}
        else:
            records[-1]["response"] = {
                "status_code": response.status_code,
                "body": sanitize(json.loads(body)),
            }

    http = None
    if client_factory:
        client = client_factory(config, on_attempt=on_attempt)
    elif capture_dir:
        http = httpx.AsyncClient(
            timeout=config.timeout_seconds,
            event_hooks={"request": [capture_request], "response": [capture_response]},
        )
        client = LLMClient(build_adapter(config, http_client=http), on_attempt=on_attempt)
    else:
        client = create_client(config, on_attempt=on_attempt)

    def observe(response):
        if response.model not in report.observed_models:
            report.observed_models.append(response.model)
        return response

    calls = 0

    async def invoke(request, stream=False):
        nonlocal calls
        if calls >= profile.limits.max_attempts:
            raise ProbeLimitReached
        calls += 1
        if not stream:
            return observe(await client.generate(request))
        async with client.stream(request) as events:
            async for event in events:
                if isinstance(event, ResponseCompleted):
                    return observe(event.response)
        raise RuntimeError("missing completion")

    try:
        async with client:
            for scenario in scenarios:
                try:
                    path = Path(f"tests/scenarios/{scenario}.json")
                    if not path.is_file():
                        report.results[scenario] = ScenarioResult(
                            status="not_run", reason="scenario_unavailable"
                        )
                        continue
                    request = GenerateRequest.model_validate_json(path.read_text())
                    request.max_output_tokens = profile.limits.max_output_tokens
                    response = await invoke(request, scenario == "stream")
                    if scenario in {"tools", "conversation"}:
                        history = [*request.messages, response.message]
                        if scenario == "tools":
                            if not response.tool_calls:
                                report.results[scenario] = ScenarioResult(
                                    status="failed", reason="expected_tool_call"
                                )
                                continue
                            if any(
                                t.name != "weather" or t.arguments is None or not t.complete
                                for t in response.tool_calls
                            ):
                                report.results[scenario] = ScenarioResult(
                                    status="failed", reason="invalid_probe_tool_call"
                                )
                                continue
                            history.append(
                                Message(
                                    role="tool",
                                    content=[
                                        ToolResultBlock(
                                            tool_call_id=t.id, content='{"weather":"sunny"}'
                                        )
                                        for t in response.tool_calls
                                    ],
                                )
                            )
                        else:
                            history.append(
                                Message(role="user", content=[TextBlock(text="Continue briefly.")])
                            )
                        response = await invoke(
                            request.model_copy(
                                update={
                                    "messages": history,
                                    "tool_choice": ToolChoice(mode="auto")
                                    if request.tools
                                    else None,
                                }
                            )
                        )
                    if scenario == "usage" and response.usage.completeness != "complete":
                        report.results[scenario] = ScenarioResult(
                            status="not_run", reason="usage_not_reported"
                        )
                        continue
                    good = bool(response.text) and response.finish_reason not in {
                        "length",
                        "blocked",
                    }
                    report.results[scenario] = ScenarioResult(
                        status="passed" if good else "failed",
                        reason=None if good else "incomplete_or_empty_response",
                    )
                except ProbeLimitReached:
                    report.results[scenario] = ScenarioResult(
                        status="not_run", reason="call_limit_reached"
                    )
                except UnsupportedFeatureError as exc:
                    report.results[scenario] = ScenarioResult(
                        status="not_run" if exc.code == "feature_unknown" else "unsupported",
                        reason="feature_unverified"
                        if exc.code == "feature_unknown"
                        else "feature_not_supported",
                    )
                except LLMError:
                    report.results[scenario] = ScenarioResult(
                        status="failed", reason="provider_request_failed"
                    )
    finally:
        if http:
            await http.aclose()
        if capture_dir:
            target = Path(capture_dir)
            target.mkdir(parents=True, exist_ok=True)
            (target / "capture.json").write_text(
                json.dumps(
                    {
                        "origin": "captured",
                        "versions": versions,
                        "verified_at": report.verified_at,
                        "records": records,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    report.usage = ledger.summary()
    return report
