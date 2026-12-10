from typing import Any

from ..errors import InvalidRequestError, ProtocolError
from ..models import (
    ContentBlock,
    GenerateResponse,
    Message,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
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
from ..usage import TokenUsage
from .base import VisibleBlocks, attach_state
from .openai_chat import dump, finish_reason


class AnthropicMessagesAdapter:
    def __init__(self, config, profile, sdk_client=None):
        self.config, self.profile, self.sdk = config, profile, sdk_client
        self.capabilities = profile.capabilities_for(config)

    def build_request(self, request):
        options = self.profile.map_options(request, self.config)
        options["max_tokens"] = options.pop("max_output_tokens")
        if "stop" in options:
            options["stop_sequences"] = options.pop("stop")
        messages: list[dict[str, Any]] = []
        for msg in request.messages:
            if msg.provider_state:
                blocks = msg.provider_state.payload.get("content")
                if not isinstance(blocks, list):
                    raise ProtocolError("Malformed conversation state")
            else:
                blocks = []
                for block in msg.content:
                    if isinstance(block, TextBlock):
                        blocks.append({"type": "text", "text": block.text})
                    elif isinstance(block, ToolCallBlock):
                        if not block.complete or block.arguments is None:
                            raise InvalidRequestError("Cannot send incomplete tool arguments")
                        blocks.append(
                            {
                                "type": "tool_use",
                                "id": block.id,
                                "name": block.name,
                                "input": block.arguments,
                            }
                        )
                    elif isinstance(block, ToolResultBlock):
                        blocks.append(
                            {
                                "type": "tool_result",
                                "tool_use_id": block.tool_call_id,
                                "content": block.content,
                                "is_error": block.is_error,
                            }
                        )
            role = "user" if msg.role == "tool" else msg.role
            if messages and messages[-1]["role"] == role:
                messages[-1]["content"].extend(blocks)
            else:
                messages.append({"role": role, "content": blocks})
        result = {"model": self.config.model, "messages": messages, **options}
        if (system := output_system(request)) is not None:
            result["system"] = system
        if request.tools:
            result["tools"] = [
                {
                    "name": t.name,
                    "input_schema": t.parameters,
                    **({"description": t.description} if t.description is not None else {}),
                }
                for t in request.tools
            ]
        if choice := request.tool_choice:
            result["tool_choice"] = {
                "type": {"required": "any", "named": "tool"}.get(choice.mode, choice.mode)
            }
            if choice.name:
                result["tool_choice"]["name"] = choice.name
        if native := self.profile.native_options(request, self.config):
            result["extra_body"] = native
        return result

    def normalize(self, raw):
        blocks: list[ContentBlock] = []
        for block in raw.get("content") or []:
            kind = block["type"]
            if kind == "text":
                blocks.append(TextBlock(text=block["text"]))
            elif kind == "tool_use":
                import json

                blocks.append(
                    ToolCallBlock(
                        id=block["id"],
                        name=block["name"],
                        arguments_json=json.dumps(block["input"]),
                        complete=raw.get("stop_reason") != "max_tokens",
                    )
                )
            elif kind not in {"thinking", "redacted_thinking"}:
                raise ProtocolError("Unsupported Anthropic content block")
        message = Message(role="assistant", content=blocks)
        attach_state(message, self.config, {"content": raw.get("content") or []})
        reason = raw.get("stop_reason")
        return GenerateResponse(
            provider=self.config.provider,
            model=raw.get("model") or self.config.model,
            request_id=raw.get("id"),
            message=message,
            finish_reason=finish_reason(reason),
            provider_finish_reason=reason,
            usage=self.profile.normalize_usage(raw.get("usage") or {}),
        )

    async def generate(self, request):
        return self.normalize(dump(await self.sdk.messages.create(**self.build_request(request))))

    def stream(self, request):
        async def events():
            usage = TokenUsage()
            visible = VisibleBlocks()
            stopped = False
            async with self.sdk.messages.stream(**self.build_request(request)) as native:
                yield ResponseStarted()
                async for event in native:
                    raw = dump(event)
                    kind = raw["type"]
                    if kind == "message_start":
                        usage = self.profile.normalize_usage(raw["message"].get("usage") or {})
                        yield UsageUpdated(usage=usage)
                    elif kind == "content_block_start":
                        block = raw["content_block"]
                        if block["type"] in {"text", "tool_use"}:
                            visible.index((raw["index"],))
                        if block["type"] == "tool_use":
                            yield ToolCallDelta(
                                block_index=visible.index((raw["index"],)),
                                id=block["id"],
                                name=block["name"],
                            )
                        elif block["type"] == "text" and block.get("text"):
                            yield TextDelta(
                                block_index=visible.index((raw["index"],)), text=block["text"]
                            )
                        elif block["type"] not in {"text", "thinking", "redacted_thinking"}:
                            raise ProtocolError("Unsupported Anthropic stream content")
                    elif kind == "content_block_delta":
                        delta = raw["delta"]
                        if delta["type"] == "text_delta":
                            yield TextDelta(
                                block_index=visible.index((raw["index"],)), text=delta["text"]
                            )
                        elif delta["type"] == "input_json_delta":
                            yield ToolCallDelta(
                                block_index=visible.index((raw["index"],)),
                                arguments_delta=delta["partial_json"],
                            )
                    elif kind == "message_delta":
                        usage = self.profile.normalize_usage(raw.get("usage") or {}, previous=usage)
                        yield UsageUpdated(usage=usage)
                    elif kind == "message_stop":
                        stopped = True
                if not stopped:
                    raise ProtocolError("Truncated Anthropic stream")
                final = dump(await native.get_final_message())
                response = self.normalize(final)
                keys = [
                    (i,)
                    for i, block in enumerate(final.get("content") or [])
                    if block.get("type") in {"text", "tool_use"}
                ]
                visible.finish(response.message, keys, self.config)
                response.usage = usage
                yield ResponseCompleted(response=response)

        return LLMStream(events())

    async def aclose(self):
        await self.sdk.close()
