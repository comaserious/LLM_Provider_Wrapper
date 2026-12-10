from typing import Any

from ..errors import ProtocolError, UnsupportedFeatureError
from ..models import (
    ContentBlock,
    GenerateRequest,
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
from ..usage import TokenUsage
from .base import VisibleBlocks, attach_state


def finish_reason(reason, has_tools=False):
    if reason in {"length", "max_tokens", "max_output_tokens", "MAX_TOKENS"}:
        return "length"
    if reason in {
        "content_filter",
        "refusal",
        "safety",
        "SAFETY",
        "RECITATION",
        "PROHIBITED_CONTENT",
        "SPII",
        "BLOCKLIST",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
    }:
        return "blocked"
    if reason in {"tool_calls", "tool_use", "function_call"}:
        return "tool_call"
    if reason in {"stop", "end_turn", "stop_sequence", "STOP", "completed"}:
        return "tool_call" if has_tools else "stop"
    return "other"


def dump(value):
    return (
        value.model_dump(mode="json", exclude_none=True) if hasattr(value, "model_dump") else value
    )


class OpenAIChatAdapter:
    def __init__(self, config, profile, sdk_client=None):
        self.config, self.profile = config, profile
        self.capabilities = profile.capabilities_for(config)
        self.sdk = sdk_client

    def build_request(self, request: GenerateRequest, *, stream=False) -> dict[str, Any]:
        options = self.profile.map_options(request, self.config)
        if "max_output_tokens" in options:
            field = "max_completion_tokens" if self.config.provider == "openai" else "max_tokens"
            options[field] = options.pop("max_output_tokens")
        messages: list[dict[str, Any]] = []
        if (system := output_system(request)) is not None:
            messages.append({"role": "system", "content": system})
        for m in request.messages:
            if m.provider_state:
                state_message = m.provider_state.payload.get("message")
                if not isinstance(state_message, dict):
                    raise ProtocolError("Malformed conversation state")
                messages.append(state_message)
                continue
            seen_call = False
            for block in m.content:
                if isinstance(block, ToolCallBlock):
                    seen_call = True
                elif isinstance(block, TextBlock) and seen_call:
                    raise UnsupportedFeatureError(
                        "Chat cannot preserve text after tool-call blocks"
                    )
            text = "".join(b.text for b in m.content if isinstance(b, TextBlock))
            calls = [b for b in m.content if isinstance(b, ToolCallBlock)]
            if m.role == "tool":
                for b in m.content:
                    if isinstance(b, ToolResultBlock):
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": b.tool_call_id,
                                "content": tool_result_content(b),
                            }
                        )
            else:
                native: dict[str, Any] = {
                    "role": m.role,
                    "content": text or (None if calls else ""),
                }
                if calls:
                    native["tool_calls"] = [
                        {
                            "type": "function",
                            "id": b.id,
                            "function": {"name": b.name, "arguments": b.arguments_json},
                        }
                        for b in calls
                    ]
                messages.append(native)
        result = {"model": self.config.model, "messages": messages, **options}
        if request.tools:
            result["tools"] = [
                {"type": "function", "function": t.model_dump(exclude_none=True)}
                for t in request.tools
            ]
        if choice := request.tool_choice:
            result["tool_choice"] = (
                {"type": "function", "function": {"name": choice.name}}
                if choice.mode == "named"
                else choice.mode
            )
        if stream:
            result["stream"] = True
            if self.capabilities.features.get("usage") == "supported":
                result["stream_options"] = {"include_usage": True}
        if native := self.profile.native_options(request, self.config):
            result["extra_body"] = native
        return result

    def normalize(self, raw: dict) -> GenerateResponse:
        choices = raw.get("choices") or []
        if len(choices) != 1:
            raise ProtocolError("Expected exactly one completion choice")
        choice = choices[0]
        native = choice["message"]
        if native.get("audio") or isinstance(native.get("content"), list):
            raise ProtocolError("Unsupported response content")
        blocks: list[ContentBlock] = []
        if native.get("content") is not None:
            blocks.append(TextBlock(text=native["content"]))
        for call in native.get("tool_calls") or []:
            if call.get("type") != "function":
                raise ProtocolError("Unsupported tool type")
            blocks.append(
                ToolCallBlock(
                    id=call["id"],
                    name=call["function"]["name"],
                    arguments_json=call["function"]["arguments"],
                    complete=choice.get("finish_reason") != "length",
                )
            )
        msg = Message(role="assistant", content=blocks)
        replay = {
            k: v
            for k, v in native.items()
            if k in {"role", "content", "tool_calls", "reasoning_content", "refusal"}
        }
        attach_state(msg, self.config, {"message": replay})
        reason = choice.get("finish_reason")
        if native.get("refusal"):
            reason = "refusal"
        return GenerateResponse(
            provider=self.config.provider,
            model=raw.get("model") or self.config.model,
            request_id=raw.get("id"),
            message=msg,
            finish_reason=finish_reason(reason, bool(native.get("tool_calls"))),
            provider_finish_reason=reason,
            usage=self.profile.normalize_usage(raw.get("usage") or {}),
        )

    async def generate(self, request):
        return self.normalize(
            dump(await self.sdk.chat.completions.create(**self.build_request(request)))
        )

    def stream(self, request):
        async def events():
            native = await self.sdk.chat.completions.create(
                **self.build_request(request, stream=True)
            )
            visible = VisibleBlocks()
            text, reasoning, refusal = "", "", ""
            calls: dict[int, dict[str, Any]] = {}
            usage = TokenUsage()
            reason = None
            response_id = None
            model = self.config.model
            try:
                yield ResponseStarted()
                async for event in native:
                    raw = dump(event)
                    response_id = raw.get("id", response_id)
                    model = raw.get("model", model)
                    if raw.get("usage"):
                        usage = self.profile.normalize_usage(raw["usage"], previous=usage)
                        yield UsageUpdated(usage=usage)
                    for choice in raw.get("choices", []):
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            text += delta["content"]
                            yield TextDelta(
                                block_index=visible.index(("text", 0)), text=delta["content"]
                            )
                        reasoning += delta.get("reasoning_content") or ""
                        refusal += delta.get("refusal") or ""
                        for part in delta.get("tool_calls") or []:
                            idx = part["index"]
                            call = calls.setdefault(
                                idx,
                                {
                                    "type": "function",
                                    "id": "",
                                    "function": {"name": "", "arguments": ""},
                                },
                            )
                            fn = part.get("function") or {}
                            if part.get("id"):
                                call["id"] = part["id"]
                            if fn.get("name"):
                                call["function"]["name"] += fn["name"]
                            call["function"]["arguments"] += fn.get("arguments") or ""
                            yield ToolCallDelta(
                                block_index=visible.index(("tool", idx)),
                                id=part.get("id"),
                                name=fn.get("name"),
                                arguments_delta=fn.get("arguments") or "",
                            )
                        reason = choice.get("finish_reason") or reason
                if reason is None:
                    raise ProtocolError("Truncated completion stream")
                message: dict[str, Any] = {"role": "assistant", "content": text or None}
                if calls:
                    message["tool_calls"] = [calls[i] for i in sorted(calls)]
                if reasoning:
                    message["reasoning_content"] = reasoning
                if refusal:
                    message["refusal"] = refusal
                response = self.normalize(
                    {
                        "id": response_id,
                        "model": model,
                        "choices": [{"message": message, "finish_reason": reason}],
                    }
                )
                response.usage = usage
                keys = ([("text", 0)] if text else []) + [("tool", i) for i in sorted(calls)]
                visible.finish(response.message, keys, self.config)
                yield ResponseCompleted(response=response)
            finally:
                await native.close()

        return LLMStream(events())

    async def aclose(self):
        await self.sdk.close()
