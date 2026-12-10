"""Agent-side orchestration example; the wrapper never executes tools itself."""

import json
import uuid

from llm_provider_wrapper import (
    GenerateRequest,
    Message,
    ToolChoice,
    ToolResultBlock,
    UsageAccumulator,
)
from llm_provider_wrapper.errors import InvalidRequestError


async def run_tool_roundtrip(client, request: GenerateRequest, *, max_steps=4):
    ledger = UsageAccumulator()
    request = request.model_copy(update={"run_id": request.run_id or uuid.uuid4().hex})
    for _ in range(max_steps):
        response = await client.generate(request)
        for attempt in response.attempts:
            ledger.record(attempt)
        if not response.tool_calls:
            return response, ledger.summary(run_id=request.run_id)
        results = []
        for call in response.tool_calls:
            if (
                call.name != "weather"
                or not call.complete
                or call.arguments is None
                or not isinstance(call.arguments.get("city"), str)
            ):
                raise InvalidRequestError("Refusing invalid or unknown example tool call")
            results.append(
                ToolResultBlock(
                    tool_call_id=call.id,
                    content=json.dumps({"city": call.arguments["city"], "weather": "sunny"}),
                )
            )
        request = request.model_copy(
            update={
                "tool_choice": ToolChoice(mode="auto") if request.tools else None,
                "messages": [
                    *request.messages,
                    response.message,
                    Message(role="tool", content=results),
                ],
            }
        )
    raise InvalidRequestError("Example agent exceeded its model-call limit")
