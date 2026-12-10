import builtins
import hashlib
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .usage import AttemptRecord, TokenUsage


def _reject_nonfinite(value):
    raise ValueError("non-finite JSON number")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TextBlock(StrictModel):
    type: Literal["text"] = "text"
    text: str


class ToolCallBlock(StrictModel):
    type: Literal["tool_call"] = "tool_call"
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments_json: str
    arguments: dict[str, JsonValue] | None = None
    parse_error: str | None = None
    complete: bool = True

    @model_validator(mode="after")
    def parse_arguments(self):
        try:
            value = json.loads(
                self.arguments_json, parse_constant=_reject_nonfinite, parse_float=_finite_float
            )
            if not isinstance(value, dict):
                raise ValueError("arguments must be an object")
            self.arguments = value
            self.parse_error = None
        except ValueError, TypeError:
            self.arguments = None
            self.parse_error = "invalid_tool_arguments"
        return self


class ToolResultBlock(StrictModel):
    type: Literal["tool_result"] = "tool_result"
    tool_call_id: str = Field(min_length=1)
    content: str
    is_error: bool = False


def tool_result_content(result: ToolResultBlock) -> str:
    return (
        json.dumps({"is_error": True, "content": result.content}, ensure_ascii=False)
        if result.is_error
        else result.content
    )


ContentBlock = Annotated[TextBlock | ToolCallBlock | ToolResultBlock, Field(discriminator="type")]


class ContinuationState(StrictModel):
    schema_version: Literal[1] = 1
    provider: str
    transport: str
    model: str
    endpoint_id: str
    message_digest: str
    payload: dict[str, JsonValue]


class Message(StrictModel):
    role: Literal["user", "assistant", "tool"]
    content: list[ContentBlock]
    provider_state: ContinuationState | None = None

    @model_validator(mode="after")
    def validate_role(self):
        allowed = {
            "user": (TextBlock,),
            "assistant": (TextBlock, ToolCallBlock),
            "tool": (ToolResultBlock,),
        }[self.role]
        if not self.content and self.role != "assistant":
            raise ValueError("empty message")
        if any(not isinstance(b, allowed) for b in self.content):
            raise ValueError("content not allowed for message role")
        if self.provider_state is not None and self.role != "assistant":
            raise ValueError("only assistant messages carry provider state")
        return self


def message_digest(message: Message) -> str:
    value = {"role": message.role, "content": [b.model_dump() for b in message.content]}
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


class ToolDefinition(StrictModel):
    name: str = Field(min_length=1)
    description: str | None = None
    parameters: dict[str, JsonValue]


class ToolChoice(StrictModel):
    mode: Literal["auto", "none", "required", "named"]
    name: str | None = None

    @model_validator(mode="after")
    def validate_name(self):
        if (self.mode == "named") != bool(self.name):
            raise ValueError("named choice requires a name, other modes do not")
        return self


ReasoningEffort = Literal["minimal", "low", "medium", "high", "xhigh", "max"]


class ReasoningConfig(StrictModel):
    enabled: bool = Field(default=True, strict=True)
    effort: ReasoningEffort | None = None
    budget_tokens: int | None = Field(default=None, gt=0, strict=True)

    @model_validator(mode="after")
    def validate_controls(self):
        if not self.enabled and (self.effort is not None or self.budget_tokens is not None):
            raise ValueError("reasoning off cannot specify effort or budget_tokens")
        if self.effort is not None and self.budget_tokens is not None:
            raise ValueError("choose reasoning effort or budget_tokens")
        return self


class PromptCacheConfig(StrictModel):
    """Opt into automatic prefix caching; no policy guarantees a cache hit."""

    mode: Literal["provider_default", "auto"] = "provider_default"
    ttl_seconds: int | None = Field(default=None, gt=0, strict=True)
    key: str | None = Field(default=None, min_length=1, max_length=256, strict=True)

    @model_validator(mode="after")
    def validate_controls(self):
        if self.mode != "auto" and (self.ttl_seconds is not None or self.key is not None):
            raise ValueError("Cache TTL/key require mode=auto")
        if self.key is not None and not self.key.strip():
            raise ValueError("Cache key must not be blank")
        return self


class OutputFormat(StrictModel):
    type: Literal["json_schema", "json_object"] = "json_schema"
    name: str = Field(default="response", min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    json_schema: dict[str, JsonValue]

    @model_validator(mode="after")
    def validate_schema(self):
        from .structured import validate_schema

        validate_schema(self.json_schema, strict=self.type == "json_schema")
        return self

    @classmethod
    def from_pydantic(
        cls,
        output_type: builtins.type[BaseModel],
        *,
        mode: Literal["json_schema", "json_object"] = "json_schema",
    ):
        from .structured import strict_schema

        schema = output_type.model_json_schema(mode="validation")
        if mode == "json_schema":
            schema = strict_schema(schema)
        return cls(type=mode, name=output_type.__name__, json_schema=schema)


class StructuredOutput(StrictModel):
    status: Literal["valid", "invalid", "refused", "incomplete", "tool_call"]
    data: JsonValue = None
    errors: tuple[str, ...] = ()


class GenerateRequest(StrictModel):
    messages: list[Message] = Field(min_length=1)
    system: str | None = None
    tools: list[ToolDefinition] = Field(default_factory=list)
    tool_choice: ToolChoice | None = None
    max_output_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0)
    top_p: float | None = Field(default=None, ge=0, le=1)
    stop: list[str] | None = None
    reasoning: ReasoningConfig | None = None
    output_format: OutputFormat | None = None
    prompt_cache: PromptCacheConfig | None = None
    provider_options: dict[str, JsonValue] = Field(default_factory=dict)
    run_id: str | None = None

    @model_validator(mode="after")
    def validate_tools(self):
        names = [t.name for t in self.tools]
        if len(names) != len(set(names)):
            raise ValueError("duplicate tool names")
        if self.tool_choice and self.tool_choice.mode != "none" and not self.tools:
            raise ValueError("tool_choice requires tools")
        if (
            self.tool_choice
            and self.tool_choice.mode == "named"
            and self.tool_choice.name not in names
        ):
            raise ValueError("chosen tool is not defined")
        pending: dict[str, ToolCallBlock] = {}
        for m in self.messages:
            for b in m.content:
                if isinstance(b, ToolCallBlock):
                    if b.id in pending:
                        raise ValueError("duplicate tool call id")
                    pending[b.id] = b
                elif isinstance(b, ToolResultBlock):
                    call = pending.pop(b.tool_call_id, None)
                    if call is None or not call.complete or call.parse_error:
                        raise ValueError("tool result must reference a valid pending call")
        return self


FinishReason = Literal["stop", "tool_call", "length", "blocked", "other"]


class GenerateResponse(StrictModel):
    provider: str
    model: str
    request_id: str | None = None
    message: Message
    finish_reason: FinishReason = "stop"
    provider_finish_reason: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    attempts: tuple[AttemptRecord, ...] = ()
    diagnostics: tuple[str, ...] = ()
    structured_output: StructuredOutput | None = None

    @property
    def text(self) -> str:
        return "".join(b.text for b in self.message.content if isinstance(b, TextBlock))

    @property
    def tool_calls(self) -> list[ToolCallBlock]:
        return [b for b in self.message.content if isinstance(b, ToolCallBlock)]

    @property
    def continuation(self) -> ContinuationState | None:
        return self.message.provider_state


class ParsedResponse[T: BaseModel](StrictModel):
    response: GenerateResponse
    parsed: T | None = None
