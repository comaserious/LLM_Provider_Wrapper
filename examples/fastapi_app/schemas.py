from llm_provider_wrapper.models import ContentBlock, GenerateRequest, GenerateResponse, StrictModel


class PublicMessage(StrictModel):
    role: str
    content: list[ContentBlock]


class ChatRequest(StrictModel):
    """The example keeps server connection settings and opaque state off the HTTP boundary."""

    messages: list[PublicMessage]
    system: str | None = None
    max_output_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    stop: list[str] | None = None

    def to_request(self, run_id: str) -> GenerateRequest:
        return GenerateRequest.model_validate({**self.model_dump(), "run_id": run_id})


def public_response(response: GenerateResponse) -> dict:
    return {
        "provider": response.provider,
        "model": response.model,
        "request_id": response.request_id,
        "text": response.text,
        "message": response.message.model_dump(exclude={"provider_state"}),
        "tool_calls": [t.model_dump() for t in response.tool_calls],
        "finish_reason": response.finish_reason,
        "usage": response.usage.model_dump(),
        "diagnostics": list(response.diagnostics),
    }
