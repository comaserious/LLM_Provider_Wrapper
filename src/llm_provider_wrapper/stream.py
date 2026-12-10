from collections.abc import AsyncIterator
from typing import Annotated, Literal

from pydantic import Field

from .models import GenerateResponse, StrictModel
from .usage import AttemptRecord, TokenUsage


class ResponseStarted(StrictModel):
    type: Literal["response_started"] = "response_started"


class TextDelta(StrictModel):
    type: Literal["text_delta"] = "text_delta"
    block_index: int = 0
    text: str


class ToolCallDelta(StrictModel):
    type: Literal["tool_call_delta"] = "tool_call_delta"
    block_index: int
    id: str | None = None
    name: str | None = None
    arguments_delta: str = ""


class UsageUpdated(StrictModel):
    type: Literal["usage_updated"] = "usage_updated"
    usage: TokenUsage


class ResponseCompleted(StrictModel):
    type: Literal["response_completed"] = "response_completed"
    response: GenerateResponse


StreamEvent = Annotated[
    ResponseStarted | TextDelta | ToolCallDelta | UsageUpdated | ResponseCompleted,
    Field(discriminator="type"),
]


class LLMStream:
    """Always use async with (or explicitly aclose) when stopping early."""

    def __init__(
        self, source: AsyncIterator[StreamEvent], attempts: list[AttemptRecord] | None = None
    ):
        self._source = source
        self._attempts = attempts if attempts is not None else []
        self._closed = False

    @property
    def attempts(self) -> tuple[AttemptRecord, ...]:
        return tuple(self._attempts)

    def __aiter__(self) -> "LLMStream":
        return self

    async def __anext__(self) -> StreamEvent:
        if self._closed:
            raise StopAsyncIteration
        return await anext(self._source)

    async def aclose(self) -> None:
        if not self._closed:
            self._closed = True
            close = getattr(self._source, "aclose", None)
            if close:
                await close()

    async def __aenter__(self) -> "LLMStream":
        return self

    async def __aexit__(self, *args):
        await self.aclose()
