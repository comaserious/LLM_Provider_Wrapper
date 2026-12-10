import json
import os
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from llm_provider_wrapper import ProviderConfig
from llm_provider_wrapper.client import LLMClient
from llm_provider_wrapper.errors import InvalidRequestError, LLMError, UnsupportedFeatureError
from llm_provider_wrapper.factory import create_client
from llm_provider_wrapper.stream import ResponseCompleted

from .schemas import ChatRequest, public_response


async def event_stream(client, request):
    try:
        async with client.stream(request) as events:
            async for event in events:
                data = (
                    {"type": event.type, "response": public_response(event.response)}
                    if isinstance(event, ResponseCompleted)
                    else event.model_dump()
                )
                yield f"event: {event.type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    except LLMError:
        yield 'event: error\ndata: {"type":"error","code":"provider_error"}\n\n'


def create_app(client_factory) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        async with client_factory() as client:
            app.state.llm = client
            yield

    app = FastAPI(lifespan=lifespan)

    def get_client(request: Request) -> LLMClient:
        return request.app.state.llm

    def convert(body):
        try:
            return body.to_request(uuid.uuid4().hex)
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid common request") from None

    @app.post("/chat")
    async def chat(body: ChatRequest, client: LLMClient = Depends(get_client)):
        request = convert(body)
        try:
            return public_response(await client.generate(request))
        except UnsupportedFeatureError, InvalidRequestError:
            raise HTTPException(
                status_code=400, detail="Unsupported or invalid model request"
            ) from None
        except LLMError:
            raise HTTPException(status_code=502, detail="Model provider request failed") from None

    @app.post("/chat/stream")
    async def stream(body: ChatRequest, client: LLMClient = Depends(get_client)):
        return StreamingResponse(
            event_stream(client, convert(body)),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    return app


def from_env() -> LLMClient:
    # No key or .env is read until server startup.
    config = ProviderConfig(
        provider=os.getenv("LLM_PROVIDER", "local"),
        model=os.environ["LLM_MODEL"],
        base_url=os.getenv("LLM_BASE_URL"),
        capabilities={"stream": "supported"},
    )
    return create_client(config)


app = create_app(from_env)
