import json
from contextlib import aclosing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from llm_provider_wrapper import GenerateRequest, ProviderConfig, get_model_profile
from llm_provider_wrapper.models import StrictModel

from .catalog import PROVIDERS, Catalog, base_url, provider_catalog
from .trace import Redactor, execute, stream_execute

STATIC = Path(__file__).parent / "static"


class RunInput(StrictModel):
    provider: str
    model: str = Field(min_length=1, max_length=512)
    transport: str | None = None
    request: GenerateRequest
    stream: bool = False

    @model_validator(mode="after")
    def resolve(self):
        if self.provider not in PROVIDERS:
            raise ValueError("등록되지 않은 Provider입니다.")
        choices = PROVIDERS[self.provider]["transports"]
        if self.transport is None:
            self.transport = choices[0]
        if self.transport not in choices:
            raise ValueError("API 형식이 Provider와 일치하지 않습니다.")
        if self.request.max_output_tokens and self.request.max_output_tokens > 32768:
            raise ValueError("최대 출력은 32768토큰입니다.")
        return self


def create_app(*, transport=None):
    app = FastAPI(title="Provider Lab", docs_url="/api/docs", redoc_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"]
    )
    catalog = Catalog(transport)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        safe = [
            {"loc": list(e["loc"]), "type": e["type"], "message": e["msg"]} for e in error.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "type": "validation_error",
                    "message": "요청 JSON과 필드를 확인하세요.",
                    "details": Redactor().clean(safe),
                }
            },
        )

    @app.get("/api/catalog")
    async def get_catalog():
        return {"providers": Redactor().clean(provider_catalog())}

    @app.get("/api/models/{provider}")
    async def get_models(provider: str, refresh: bool = False):
        if provider not in PROVIDERS:
            raise HTTPException(404, "등록되지 않은 Provider입니다.")
        return Redactor().clean(await catalog.models(provider, refresh=refresh))

    def resolve_profile(provider, model, transport):
        if provider not in PROVIDERS:
            raise HTTPException(404, "등록되지 않은 Provider입니다.")
        choices = PROVIDERS[provider]["transports"]
        selected = transport or choices[0]
        if selected not in choices:
            raise HTTPException(422, "API 형식이 Provider와 일치하지 않습니다.")
        try:
            config = ProviderConfig(
                provider=provider, model=model, transport=selected, base_url=base_url(provider)
            )
        except ValueError:
            raise HTTPException(422, "서버의 Provider 설정을 확인하세요.") from None
        return get_model_profile(config)

    @app.get("/api/profile/{provider}")
    async def model_profile(
        provider: str,
        model: str = Query(min_length=1, max_length=512),
        transport: str | None = None,
    ):
        return resolve_profile(provider, model, transport).model_dump(mode="json")

    @app.get("/api/reasoning/{provider}")
    async def reasoning_support(
        provider: str,
        model: str = Query(min_length=1, max_length=512),
        transport: str | None = None,
    ):
        return resolve_profile(provider, model, transport).reasoning.model_dump(mode="json")

    @app.post("/api/run")
    async def run(body: RunInput, request: Request):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "이 화면과 같은 Origin에서만 실행할 수 있습니다.")
        return await execute(body, transport=transport)

    @app.post("/api/run/stream")
    async def run_stream(body: RunInput, request: Request):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "이 화면과 같은 Origin에서만 실행할 수 있습니다.")

        async def frames():
            async with aclosing(stream_execute(body, transport=transport)) as events:
                async for event in events:
                    yield (
                        "event: "
                        + event["type"]
                        + "\ndata: "
                        + json.dumps(event, ensure_ascii=False)
                        + "\n\n"
                    )

        return StreamingResponse(
            frames(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # Static route registration is conditional for API-only deployments/tests.
    if STATIC.is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
