import json
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from llm_provider_wrapper import GenerateRequest, GenerateResponse
from llm_provider_wrapper.models import StrictModel
from llm_provider_wrapper.stream import StreamEvent
from tests.helpers.profiles import load_profile


class FixtureMetadata(StrictModel):
    origin: Literal["synthetic", "captured"]
    versions: dict[str, str]
    verified_at: str | None = None
    redacted_fields: list[str] = Field(default_factory=list)


class ReplayCase(StrictModel):
    common_request: GenerateRequest
    native_request_expected: dict
    native_responses: list[dict]
    common_response_expected: dict
    metadata: FixtureMetadata


class ReplayResult(BaseModel):
    request_matches: bool
    response: GenerateResponse
    events: list[StreamEvent]


def load_case(profile_id: str, scenario: str) -> ReplayCase:
    raw = json.loads(Path(f"tests/fixtures/providers/{profile_id}/{scenario}.json").read_text())
    expected = json.loads(Path(f"tests/expected/{profile_id}/{scenario}.json").read_text())
    return ReplayCase.model_validate({**raw, **expected})


async def run_replay(profile_id: str, scenario: str, *, stream=False) -> ReplayResult:
    from llm_provider_wrapper.client import LLMClient
    from llm_provider_wrapper.factory import build_adapter

    profile = load_profile(Path(f"tests/profiles/{profile_id}.yaml"))
    case = load_case(profile_id, scenario)
    pending = list(case.native_responses)
    requests = []

    async def handler(request):
        requests.append(json.loads(request.content))
        raw = pending.pop(0)
        if "events" in raw:
            wire = "".join(
                (f"event: {e['event']}\n" if e.get("event") else "")
                + f"data: {json.dumps(e['data']) if e['data'] != '[DONE]' else '[DONE]'}\n\n"
                for e in raw["events"]
            )
            return httpx.Response(200, text=wire, headers={"content-type": "text/event-stream"})
        return httpx.Response(
            raw.get("status_code", 200), json=raw["body"], headers=raw.get("headers", {})
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with LLMClient(
            build_adapter(profile.config(replay=True), http_client=http)
        ) as client:
            events = []
            if stream:
                async with client.stream(case.common_request) as source:
                    events = [event async for event in source]
                response = events[-1].response
            else:
                response = await client.generate(case.common_request)
    return ReplayResult(
        request_matches=requests == [case.native_request_expected], response=response, events=events
    )
