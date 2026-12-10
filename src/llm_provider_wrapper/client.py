import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Literal

from pydantic import BaseModel, ValidationError

from .adapters.base import ProviderAdapter
from .capabilities import validate_request
from .config import RetryPolicy
from .errors import LLMError, ProtocolError, ProviderServerError, RateLimitError, translate_error
from .models import (
    GenerateRequest,
    GenerateResponse,
    OutputFormat,
    ParsedResponse,
    StructuredOutput,
)
from .stream import LLMStream, ResponseCompleted, UsageUpdated
from .structured import validate_output
from .usage import AttemptRecord, TokenUsage

AttemptCallback = Callable[[AttemptRecord], Awaitable[None]]


def _retryable(error: LLMError) -> bool:
    return (
        isinstance(error, (RateLimitError, ProviderServerError))
        and error.status_code is not None
        and (error.status_code == 429 or 500 <= error.status_code <= 599)
    )


class LLMClient:
    def __init__(
        self,
        adapter: ProviderAdapter,
        *,
        retry: RetryPolicy | None = None,
        on_attempt: AttemptCallback | None = None,
    ):
        self.adapter = adapter
        self.retry = retry or adapter.config.retry
        self.on_attempt = on_attempt

    def _validate(self, request: GenerateRequest, *, stream: bool = False) -> GenerateRequest:
        # Boundary revalidation prevents mutated Pydantic objects bypassing the contract.
        request = GenerateRequest.model_validate(request.model_dump())
        validate_request(request, self.adapter.config, self.adapter.capabilities)
        profile = getattr(self.adapter, "profile", None)
        if profile is not None:
            profile.map_options(request, self.adapter.config)
        prepare = getattr(self.adapter, "build_request", None)
        if prepare is not None:
            prepare(request)
        if stream:
            self.adapter.capabilities.require("stream")
        return request

    async def _record(self, records, call_id, request, status, usage):
        record = AttemptRecord(
            attempt_id=uuid.uuid4().hex,
            call_id=call_id,
            run_id=request.run_id,
            provider=self.adapter.config.provider,
            model=self.adapter.config.model,
            status=status,
            usage=usage,
        )
        if self.on_attempt:
            try:
                await asyncio.wait_for(
                    self.on_attempt(record), self.adapter.config.usage_callback_timeout_seconds
                )
                record = record.model_copy(update={"recording_status": "recorded"})
            except Exception:
                record = record.model_copy(update={"recording_status": "failed"})
        records.append(record)

    def _finalize(self, response, records, request):
        diagnostics = response.diagnostics
        if any(r.recording_status == "failed" for r in records):
            diagnostics += ("usage_recording_failed",)
        finalized = response.model_copy(
            update={"attempts": tuple(records), "diagnostics": diagnostics}
        )
        return validate_output(finalized, request)

    async def _backoff(self, error, attempt):
        delay = (
            error.retry_after
            if error.retry_after is not None
            else self.retry.backoff_seconds * 2**attempt
        )
        await asyncio.sleep(min(delay, self.retry.max_delay_seconds))

    async def generate(self, request: GenerateRequest) -> GenerateResponse:
        request = self._validate(request)
        records: list[AttemptRecord] = []
        call_id = uuid.uuid4().hex
        for n in range(self.retry.max_attempts):
            try:
                response = await self.adapter.generate(request)
            except asyncio.CancelledError:
                await self._record(records, call_id, request, "cancelled", TokenUsage())
                raise
            except Exception as exc:
                error = translate_error(exc)
                await self._record(records, call_id, request, "failed", error.usage or TokenUsage())
                error.attempts = tuple(records)
                if _retryable(error) and n + 1 < self.retry.max_attempts:
                    await self._backoff(error, n)
                    continue
                raise error from None
            await self._record(records, call_id, request, "succeeded", response.usage)
            return self._finalize(response, records, request)
        raise AssertionError("unreachable")

    async def generate_parsed[T: BaseModel](
        self,
        request: GenerateRequest,
        output_type: type[T],
        *,
        mode: Literal["json_schema", "json_object"] = "json_schema",
    ) -> ParsedResponse[T]:
        from .errors import InvalidRequestError

        if request.output_format is not None:
            raise InvalidRequestError(
                "generate_parsed defines output_format; omit it in the request"
            )
        formatted = request.model_copy(
            update={"output_format": OutputFormat.from_pydantic(output_type, mode=mode)}
        )
        response = await self.generate(formatted)
        parsed = None
        if response.structured_output and response.structured_output.status == "valid":
            try:
                # JSON-mode validation preserves Pydantic's JSON types (e.g. dates)
                # while preventing coercion of ordinary scalar types.
                import json

                parsed = output_type.model_validate_json(
                    json.dumps(response.structured_output.data), strict=True
                )
            except ValidationError as error:
                safe = tuple(
                    "/" + "/".join(str(x) for x in e["loc"]) + ": " + e["type"]
                    for e in error.errors(
                        include_input=False, include_context=False, include_url=False
                    )[:10]
                )
                response = response.model_copy(
                    update={"structured_output": StructuredOutput(status="invalid", errors=safe)}
                )
        return ParsedResponse[output_type](response=response, parsed=parsed)  # type: ignore[valid-type]

    def stream(self, request: GenerateRequest) -> LLMStream:
        request = self._validate(request, stream=True)
        records: list[AttemptRecord] = []

        async def events():
            call_id = uuid.uuid4().hex
            for n in range(self.retry.max_attempts):
                usage = TokenUsage()
                status = "cancelled"
                completed = False
                emitted = False
                error: LLMError | None = None
                try:
                    async with self.adapter.stream(request) as native:
                        async for event in native:
                            if isinstance(event, UsageUpdated):
                                usage = event.usage
                            if isinstance(event, ResponseCompleted):
                                usage = event.response.usage
                                await self._record(records, call_id, request, "succeeded", usage)
                                completed = True
                                yield event.model_copy(
                                    update={
                                        "response": self._finalize(event.response, records, request)
                                    }
                                )
                            else:
                                emitted = True
                                yield event
                    if not completed:
                        raise ProtocolError("Provider stream ended without completion")
                except asyncio.CancelledError, GeneratorExit:
                    raise
                except Exception as exc:
                    status = "failed"
                    error = translate_error(exc)
                finally:
                    if not completed:
                        if error is not None and error.usage is not None:
                            usage = error.usage
                        elif usage.source != "unavailable":
                            usage = usage.model_copy(update={"completeness": "partial"})
                        await self._record(records, call_id, request, status, usage)
                if error:
                    error.attempts = tuple(records)
                    if not emitted and _retryable(error) and n + 1 < self.retry.max_attempts:
                        await self._backoff(error, n)
                        continue
                    raise error
                return

        return LLMStream(events(), records)

    async def aclose(self):
        await self.adapter.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.aclose()
