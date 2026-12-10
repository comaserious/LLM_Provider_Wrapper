import json
import uuid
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
from .base import VisibleBlocks, attach_state
from .openai_chat import dump, finish_reason


class GeminiNativeAdapter:
    def __init__(self, config, profile, sdk_client=None):
        self.config, self.profile, self.sdk = config, profile, sdk_client
        self.capabilities = profile.capabilities_for(config)

    def build_request(self, request):
        options = self.profile.map_options(request, self.config)
        if "stop" in options:
            options["stop_sequences"] = options.pop("stop")
        options["automatic_function_calling"] = {"disable": True}
        if (system := output_system(request)) is not None:
            options["system_instruction"] = system
        contents = []
        names: dict[str, Any] = {}
        for msg in request.messages:
            if msg.provider_state:
                native = msg.provider_state.payload.get("content")
                if not isinstance(native, dict):
                    raise ProtocolError("Malformed conversation state")
                contents.append(native)
                names.update(msg.provider_state.payload.get("tool_names") or {})
                continue
            parts: list[dict[str, Any]] = []
            for block in msg.content:
                if isinstance(block, TextBlock):
                    parts.append({"text": block.text})
                elif isinstance(block, ToolCallBlock):
                    if not block.complete or block.arguments is None:
                        raise InvalidRequestError("Cannot send incomplete tool arguments")
                    parts.append(
                        {
                            "function_call": {
                                "name": block.name,
                                "args": block.arguments,
                                "id": block.id,
                            }
                        }
                    )
                    names[block.id] = {"name": block.name, "native_id": block.id}
                elif isinstance(block, ToolResultBlock):
                    call = names.get(block.tool_call_id)
                    if not call:
                        raise InvalidRequestError("Missing Gemini tool call mapping")
                    function = {
                        "name": call["name"],
                        "response": {"error" if block.is_error else "result": block.content},
                    }
                    if call.get("native_id"):
                        function["id"] = call["native_id"]
                    parts.append({"function_response": function})
            contents.append(
                {"role": "model" if msg.role == "assistant" else "user", "parts": parts}
            )
        if request.tools:
            options["tools"] = [
                {
                    "function_declarations": [
                        {
                            "name": t.name,
                            "parameters_json_schema": t.parameters,
                            **({"description": t.description} if t.description is not None else {}),
                        }
                        for t in request.tools
                    ]
                }
            ]
        if choice := request.tool_choice:
            function_config: dict[str, Any] = {
                "mode": {"auto": "AUTO", "none": "NONE", "required": "ANY", "named": "ANY"}[
                    choice.mode
                ]
            }
            if choice.name:
                function_config["allowed_function_names"] = [choice.name]
            options["tool_config"] = {"function_calling_config": function_config}
        options.update(self.profile.native_options(request, self.config))
        return {"model": self.config.model, "contents": contents, "config": options}

    def normalize(self, raw, *, call_ids=None):
        candidates = raw.get("candidates") or []
        if len(candidates) > 1:
            raise ProtocolError("Expected exactly one Gemini candidate")
        blocked = (raw.get("prompt_feedback") or {}).get("block_reason")
        candidate = candidates[0] if candidates else {}
        content = candidate.get("content") or {"role": "model", "parts": []}
        blocks: list[ContentBlock] = []
        names = {}
        for index, part in enumerate(content.get("parts") or []):
            if any(
                k in part
                for k in (
                    "inline_data",
                    "file_data",
                    "executable_code",
                    "code_execution_result",
                    "tool_call",
                    "tool_response",
                )
            ):
                raise ProtocolError("Unsupported Gemini content part")
            if "text" in part and not part.get("thought"):
                blocks.append(TextBlock(text=part["text"]))
            if call := part.get("function_call"):
                call_id = (
                    call.get("id") or (call_ids or {}).get(index) or "call_" + uuid.uuid4().hex
                )
                names[call_id] = {"name": call["name"], "native_id": call.get("id")}
                blocks.append(
                    ToolCallBlock(
                        id=call_id,
                        name=call["name"],
                        arguments_json=json.dumps(call.get("args") or {}),
                        complete=candidate.get("finish_reason") != "MAX_TOKENS",
                    )
                )
        message = Message(role="assistant", content=blocks)
        attach_state(message, self.config, {"content": content, "tool_names": names})
        reason = blocked or candidate.get("finish_reason")
        if not candidates and not blocked:
            raise ProtocolError("Gemini response has no candidate")
        return GenerateResponse(
            provider=self.config.provider,
            model=raw.get("model_version") or self.config.model,
            request_id=raw.get("response_id"),
            message=message,
            finish_reason=finish_reason(reason, bool(names)),
            provider_finish_reason=reason,
            usage=self.profile.normalize_usage(raw.get("usage_metadata") or {}),
        )

    async def generate(self, request):
        return self.normalize(
            dump(await self.sdk.aio.models.generate_content(**self.build_request(request)))
        )

    def stream(self, request):
        async def events():
            native = await self.sdk.aio.models.generate_content_stream(
                **self.build_request(request)
            )
            parts: list[dict[str, Any]] = []
            call_ids: dict[int, str] = {}
            final: dict[str, Any] = {}
            visible = VisibleBlocks()
            stopped = False
            try:
                yield ResponseStarted()
                async for chunk in native:
                    raw = dump(chunk)
                    if raw.get("usage_metadata"):
                        final["usage_metadata"] = raw["usage_metadata"]
                        yield UsageUpdated(
                            usage=self.profile.normalize_usage(raw["usage_metadata"])
                        )
                    for field in ("response_id", "model_version", "prompt_feedback"):
                        if field in raw:
                            final[field] = raw[field]
                    for candidate in raw.get("candidates") or []:
                        if candidate.get("finish_reason"):
                            stopped = True
                            final["candidates"] = [
                                {**candidate, "content": {"role": "model", "parts": parts}}
                            ]
                        for part in (candidate.get("content") or {}).get("parts") or []:
                            index = len(parts)
                            parts.append(part)
                            if "text" in part and not part.get("thought"):
                                public_index = visible.index((index, "text"))
                                if part["text"]:
                                    yield TextDelta(block_index=public_index, text=part["text"])
                            if call := part.get("function_call"):
                                call_id = call.get("id") or "call_" + uuid.uuid4().hex
                                # Preserve native parts exactly, including ID absence.
                                call_ids[index] = call_id
                                yield ToolCallDelta(
                                    block_index=visible.index((index, "tool")),
                                    id=call_id,
                                    name=call["name"],
                                    arguments_delta=json.dumps(call.get("args") or {}),
                                )
                if not stopped and not (final.get("prompt_feedback") or {}).get("block_reason"):
                    raise ProtocolError("Truncated Gemini stream")
                response = self.normalize(final, call_ids=call_ids)
                keys = []
                for i, part in enumerate(parts):
                    if "text" in part and not part.get("thought"):
                        keys.append((i, "text"))
                    if part.get("function_call"):
                        keys.append((i, "tool"))
                visible.finish(response.message, keys, self.config)
                yield ResponseCompleted(response=response)
            finally:
                await native.aclose()

        return LLMStream(events())

    async def aclose(self):
        await self.sdk.aio.aclose()
        self.sdk.close()
