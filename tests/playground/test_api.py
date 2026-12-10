import json
from pathlib import Path

import httpx
import pytest

from examples.playground.app import create_app


def common():
    return {
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hello"}]}],
        "max_output_tokens": 128,
    }


@pytest.mark.parametrize("transport", ["openai_chat", "openai_responses"])
async def test_four_stages_are_real_http_and_credentials_are_masked(monkeypatch, transport):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    seen = []

    async def handler(req):
        seen.append((str(req.url), json.loads(req.content), req.headers["authorization"]))
        path = "local-generic" if transport == "openai_chat" else "openai"
        raw = json.loads(Path(f"tests/fixtures/providers/{path}/text.json").read_text())[
            "native_responses"
        ][0]["body"]
        return httpx.Response(200, json=raw, headers={"set-cookie": "secret-cookie"})

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.post(
            "/api/run",
            json={
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "transport": transport,
                "request": common(),
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert body["common_request"]["messages"][0]["content"][0]["text"] == "hello"
    assert body["exchanges"][0]["request"]["body"] == seen[0][1]
    assert body["exchanges"][0]["response"]["body"]["usage"]["total_tokens"] == 28
    assert body["common_response"]["text"] == "hello"
    assert body["common_response"]["usage"]["total_tokens"] == 28
    assert seen[0][2] == "Bearer test-private-key"
    assert "test-private-key" not in r.text and "secret-cookie" not in r.text
    assert body["exchanges"][0]["request"]["headers"]["authorization"] == "[REDACTED]"
    assert seen[0][0].endswith("/chat/completions" if transport == "openai_chat" else "/responses")


async def test_validation_failure_has_no_fabricated_wire_data(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")

    async def handler(req):
        raise AssertionError("must not send")

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        request = common()
        request["temperature"] = 0.2
        r = await c.post(
            "/api/run",
            json={
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "transport": "openai_chat",
                "request": request,
            },
        )
    body = r.json()
    assert body["status"] == "error" and body["exchanges"] == []
    assert body["common_response"] is None


async def test_native_error_and_safe_error_are_both_visible(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-private-key")

    async def handler(req):
        return httpx.Response(
            402,
            json={
                "error": {
                    "message": "Balance test-private-key",
                    "code": "insufficient_balance_error",
                    "type": "billing",
                }
            },
        )

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.post(
            "/api/run",
            json={"provider": "deepseek", "model": "deepseek-flash", "request": common()},
        )
    body = r.json()
    assert body["exchanges"][0]["response"]["status_code"] == 402
    assert body["error"]["code"] == "insufficient_balance_error"
    assert "test-private-key" not in r.text


async def test_stream_keeps_native_events_and_final_common_response(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    raw = json.loads(Path("tests/fixtures/providers/openai/stream.json").read_text())[
        "native_responses"
    ][0]["events"]

    async def handler(req):
        wire = "".join(f"event: {e['event']}\ndata: {json.dumps(e['data'])}\n\n" for e in raw)
        return httpx.Response(200, text=wire, headers={"content-type": "text/event-stream"})

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.post(
            "/api/run",
            json={
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "stream": True,
                "request": common(),
            },
        )
    body = r.json()
    assert body["status"] == "completed"
    assert (
        body["exchanges"][0]["response"]["events"][0]["data"]["type"]
        == "response.output_text.delta"
    )
    assert body["common_response"]["text"] == "hello"


async def test_catalog_never_exposes_keys_and_model_listing_is_cached(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    seen = []

    async def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, json={"data": [{"id": "gpt-5.4-mini"}, {"id": "another-model"}]})

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        catalog = await c.get("/api/catalog")
        first = await c.get("/api/models/openai")
        second = await c.get("/api/models/openai")
    assert "test-private-key" not in catalog.text
    assert first.json()["models"] == ["gpt-5.4-mini", "another-model"]
    assert second.json()["cached"] is True and len(seen) == 1


async def test_cross_origin_generation_is_rejected(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.post(
            "/api/run",
            headers={"origin": "https://unrelated.example"},
            json={"provider": "openai", "model": "m", "request": common()},
        )
    assert r.status_code == 403


async def test_static_screen_and_validation_do_not_echo_credentials(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        page = await c.get("/")
        script = await c.get("/assets/app.js")
        invalid = await c.post(
            "/api/run",
            json={"provider": "test-private-key", "model": "m", "request": common()},
        )
    assert page.status_code == script.status_code == 200
    assert "공통 요청" in page.text and "공통 응답" in page.text
    assert invalid.status_code == 422
    assert "test-private-key" not in page.text + script.text + invalid.text


async def test_local_endpoint_credentials_are_never_exposed_or_used(monkeypatch):
    monkeypatch.setenv("LOCAL_BASE_URL", "http://private-user:private-password@localhost:11434/v1")

    async def handler(req):
        raise AssertionError("credential-bearing endpoint must not be used")

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        catalog = await c.get("/api/catalog")
        models = await c.get("/api/models/local")
    assert models.json()["status"] == "error"
    assert "private-user" not in catalog.text + models.text
    assert "private-password" not in catalog.text + models.text


@pytest.mark.parametrize("raw", [[], {"data": ["invalid-entry"]}])
async def test_unexpected_model_listing_returns_manual_entry_fallback(monkeypatch, raw):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    app = create_app(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=raw)))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        models = await c.get("/api/models/openai")
    assert models.status_code == 200
    assert models.json()["status"] == "error"
    assert models.json()["models"] == []


@pytest.mark.parametrize(
    "provider,model,transport,off,efforts",
    [
        ("openai", "gpt-5.4-mini", "openai_chat", True, ["low", "medium", "high", "xhigh"]),
        ("openai", "gpt-5.4-mini", "openai_responses", True, ["low", "medium", "high", "xhigh"]),
        ("grok", "grok-4.7", "openai_responses", False, ["low", "medium", "high", "xhigh"]),
        ("kimi", "kimi-k3.1-pro", "openai_chat", False, ["low", "high", "max"]),
        (
            "gemini",
            "gemini-3.1-flash-lite",
            "gemini_native",
            False,
            ["minimal", "low", "medium", "high"],
        ),
    ],
)
async def test_reasoning_catalog_is_model_and_transport_specific(
    provider, model, transport, off, efforts
):
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.get(
            f"/api/reasoning/{provider}", params={"model": model, "transport": transport}
        )
    assert r.status_code == 200
    assert r.json()["status"] == "supported"
    assert r.json()["can_disable"] is off
    assert r.json()["efforts"] == efforts


async def test_unknown_reasoning_model_has_no_invented_controls():
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.get("/api/reasoning/local", params={"model": "some-model"})
        wrong = await c.get(
            "/api/reasoning/openai", params={"model": "gpt-5.4-mini", "transport": "gemini_native"}
        )
    assert r.status_code == 200 and r.json()["status"] == "unknown"
    assert r.json()["efforts"] == [] and r.json()["can_disable"] is False
    assert wrong.status_code == 422


@pytest.mark.parametrize("transport", ["openai_responses", "openai_chat"])
async def test_playground_transmits_common_reasoning_and_preserves_it_in_stage_one(
    monkeypatch, transport
):
    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    seen = []
    fixture = "openai" if transport == "openai_responses" else "local-generic"
    raw = json.loads(Path(f"tests/fixtures/providers/{fixture}/text.json").read_text())[
        "native_responses"
    ][0]["body"]

    async def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=raw)

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        r = await c.post(
            "/api/run",
            json={
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "transport": transport,
                "request": {**common(), "reasoning": {"enabled": True, "effort": "low"}},
            },
        )
    assert r.json()["status"] == "completed"
    assert r.json()["common_request"]["reasoning"] == {"enabled": True, "effort": "low"}
    assert r.json()["exchanges"][0]["request"]["body"] == seen[0]
    assert (
        seen[0]["reasoning"]["effort"]
        if transport == "openai_responses"
        else seen[0]["reasoning_effort"]
    ) == "low"


async def test_profile_endpoint_and_registry_catalog_share_features_and_output_modes():
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        profile = await c.get(
            "/api/profile/openai", params={"model": "gpt-5.4-mini", "transport": "openai_chat"}
        )
        old = await c.get(
            "/api/reasoning/openai", params={"model": "gpt-5.4-mini", "transport": "openai_chat"}
        )
        unknown = await c.get("/api/profile/local", params={"model": "unverified-local"})
    assert profile.status_code == 200
    data = profile.json()
    assert data["output_modes"] == ["json_schema", "json_object"]
    assert data["reasoning"] == old.json()
    assert data["features"]["tools"] == "supported"
    assert unknown.json()["output_modes"] == [] and unknown.json()["validation"] == "unknown"


async def test_playground_json_validation_is_visible_in_common_response(monkeypatch):
    from tests.replay.test_structured import SCHEMA, native_response

    monkeypatch.setenv("OPENAI_API_KEY", "test-private-key")
    raw = native_response("openai", "openai_responses", '{"count":"3"}')
    app = create_app(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=raw)))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        response = await c.post(
            "/api/run",
            json={
                "provider": "openai",
                "model": "gpt-5.4-mini",
                "request": {
                    **common(),
                    "output_format": {"type": "json_schema", "json_schema": SCHEMA},
                },
            },
        )
    data = response.json()
    assert data["status"] == "completed"
    assert data["common_response"]["structured_output"]["status"] == "invalid"
    assert data["common_response"]["structured_output"]["data"] is None
    assert data["common_response"]["usage"]["total_tokens"] == 28
    assert data["exchanges"][0]["request"]["body"]["text"]["format"]["type"] == "json_schema"


async def test_cache_profile_and_real_trace_are_consistent(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private-test-key")
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        raw = json.loads(Path("tests/fixtures/providers/anthropic/text.json").read_text())[
            "native_responses"
        ][0]["body"]
        raw["usage"] = {
            "input_tokens": 10,
            "output_tokens": 2,
            "cache_read_input_tokens": 1024,
            "cache_creation_input_tokens": 0,
        }
        return httpx.Response(200, json=raw)

    app = create_app(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        profile = (
            await c.get("/api/profile/anthropic", params={"model": "claude-haiku-5-5"})
        ).json()
        assert profile["prompt_cache"]["ttl_seconds"] == [300, 3600]
        assert profile["prompt_cache"]["enabled_by_default"] is False
        req = common() | {"prompt_cache": {"mode": "auto", "ttl_seconds": 300}}
        result = (
            await c.post(
                "/api/run",
                json={"provider": "anthropic", "model": "claude-haiku-5-5", "request": req},
            )
        ).json()
        assert result["common_request"]["prompt_cache"] == req["prompt_cache"]
        assert result["exchanges"][0]["request"]["body"]["cache_control"] == {
            "type": "ephemeral",
            "ttl": "5m",
        }
        assert result["common_response"]["usage"]["input_tokens"] == 1034
        assert result["common_response"]["usage"]["cache_read_tokens"] == 1024
        html = (await c.get("/")).text
        assert 'id="cache-mode"' in html and 'id="cache-read-tokens"' in html
