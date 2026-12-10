from ..errors import InvalidRequestError, ProtocolError, ProviderServerError
from ..models import (
    ContentBlock,
    GenerateResponse,
    Message,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
    tool_result_content,
)
from ..stream import (
    LLMStream,
    ResponseCompleted,
    ResponseStarted,
    TextDelta,
    ToolCallDelta,
    UsageUpdated,
)
from ..structured import output_system
from .base import VisibleBlocks, attach_state
from .openai_chat import dump, finish_reason


class OpenAIResponsesAdapter:
    def __init__(self, config, profile, sdk_client=None):
        self.config, self.profile, self.sdk = config, profile, sdk_client
        self.capabilities = profile.capabilities_for(config)

    def build_request(self, request, *, stream=False):
        options = self.profile.map_options(request, self.config)
        items = []
        for message in request.messages:
            if message.provider_state:
                native = message.provider_state.payload.get("items")
                if not isinstance(native, list):
                    raise ProtocolError("Malformed conversation state")
                items.extend(native)
                continue
            for block in message.content:
                if isinstance(block, TextBlock):
                    items.append({"role": message.role, "content": block.text})
                elif isinstance(block, ToolCallBlock):
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": block.id,
                            "name": block.name,
                            "arguments": block.arguments_json,
                        }
                    )
                elif isinstance(block, ToolResultBlock):
                    items.append(
                        {
                            "type": "function_call_output",
                            "call_id": block.tool_call_id,
                            "output": tool_result_content(block),
                        }
                    )
        result = {"model": self.config.model, "input": items, "store": False, **options}
        if self.config.provider == "openai":
            result["include"] = ["reasoning.encrypted_content"]
        if (system := output_system(request)) is not None:
            result["instructions"] = system
        if request.tools:
            result["tools"] = [
                {"type": "function", **t.model_dump(exclude_none=True)} for t in request.tools
            ]
        if choice := request.tool_choice:
            result["tool_choice"] = (
                {"type": "function", "name": choice.name} if choice.mode == "named" else choice.mode
            )
        if stream:
            result["stream"] = True
        if native := self.profile.native_options(request, self.config):
            result["extra_body"] = native
        return result

    def normalize(self, raw):
        blocks: list[ContentBlock] = []
        blocked = False
        if raw.get("status") == "failed":
            error = raw.get("error") or {}
            code = error.get("code")
            cls = (
                InvalidRequestError
                if code in {"invalid_prompt", "invalid_request_error", "content_policy_violation"}
                else ProviderServerError
            )
            raise cls(
                "Provider response failed",
                code=code,
                request_id=raw.get("id"),
                usage=self.profile.normalize_usage(raw.get("usage") or {}),
            )
        for item in raw.get("output") or []:
            kind = item.get("type")
            if kind == "message":
                for part in item.get("content") or []:
                    if part["type"] == "output_text":
                        blocks.append(TextBlock(text=part["text"]))
                    elif part["type"] == "refusal":
                        blocked = True
                    else:
                        raise ProtocolError("Unsupported Responses content")
            elif kind == "function_call":
                blocks.append(
                    ToolCallBlock(
                        id=item["call_id"],
                        name=item["name"],
                        arguments_json=item["arguments"],
                        complete=raw.get("status") != "incomplete",
                    )
                )
            elif kind != "reasoning":
                raise ProtocolError("Unsupported Responses output item")
        message = Message(role="assistant", content=blocks)
        attach_state(message, self.config, {"items": raw.get("output") or []})
        reason = (
            (raw.get("incomplete_details") or {}).get("reason") or raw.get("status") or "completed"
        )
        if blocked:
            reason = "refusal"
        return GenerateResponse(
            provider=self.config.provider,
            model=raw.get("model") or self.config.model,
            request_id=raw.get("id"),
            message=message,
            finish_reason=finish_reason(reason, any(isinstance(b, ToolCallBlock) for b in blocks)),
            provider_finish_reason=reason,
            usage=self.profile.normalize_usage(raw.get("usage") or {}),
        )

    async def generate(self, request):
        return self.normalize(dump(await self.sdk.responses.create(**self.build_request(request))))

    def stream(self, request):
        async def events():
            native = await self.sdk.responses.create(**self.build_request(request, stream=True))
            visible = VisibleBlocks()
            completed = False
            try:
                yield ResponseStarted()
                async for event in native:
                    raw = dump(event)
                    kind = raw["type"]
                    if kind == "response.output_text.delta":
                        yield TextDelta(
                            block_index=visible.index(
                                (raw.get("output_index", 0), raw.get("content_index", 0))
                            ),
                            text=raw["delta"],
                        )
                    elif (
                        kind == "response.output_item.added"
                        and raw.get("item", {}).get("type") == "function_call"
                    ):
                        item = raw["item"]
                        yield ToolCallDelta(
                            block_index=visible.index((raw["output_index"], -1)),
                            id=item["call_id"],
                            name=item["name"],
                        )
                    elif kind == "response.function_call_arguments.delta":
                        yield ToolCallDelta(
                            block_index=visible.index((raw["output_index"], -1)),
                            arguments_delta=raw["delta"],
                        )
                    elif kind in {"response.completed", "response.incomplete", "response.failed"}:
                        response_raw = raw["response"]
                        if response_raw.get("usage"):
                            yield UsageUpdated(
                                usage=self.profile.normalize_usage(response_raw["usage"])
                            )
                        response = self.normalize(response_raw)
                        keys = []
                        for output_index, item in enumerate(response_raw.get("output") or []):
                            if item.get("type") == "function_call":
                                keys.append((output_index, -1))
                            elif item.get("type") == "message":
                                keys.extend(
                                    (output_index, i)
                                    for i, part in enumerate(item.get("content") or [])
                                    if part.get("type") == "output_text"
                                )
                        visible.finish(response.message, keys, self.config)
                        completed = True
                        yield ResponseCompleted(response=response)
                    elif kind == "error":
                        raise ProtocolError("Provider emitted a stream error", code=raw.get("code"))
                if not completed:
                    raise ProtocolError("Truncated Responses stream")
            finally:
                await native.close()

        return LLMStream(events())

    async def aclose(self):
        await self.sdk.close()
