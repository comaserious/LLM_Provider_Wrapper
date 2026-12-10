from typing import Literal

from pydantic import Field

from .config import ProviderConfig, endpoint_id
from .errors import InvalidRequestError, UnsupportedFeatureError
from .models import GenerateRequest, StrictModel, ToolCallBlock, ToolResultBlock, message_digest


class Capabilities(StrictModel):
    features: dict[str, Literal["supported", "unsupported", "unknown"]] = Field(
        default_factory=dict
    )
    options: set[str] = Field(
        default_factory=lambda: {"max_output_tokens", "temperature", "top_p", "stop"}
    )

    def require(self, feature: str) -> None:
        if self.features.get(feature, "unknown") != "supported":
            raise UnsupportedFeatureError(
                f"Feature not declared supported: {feature}",
                code="feature_unknown"
                if self.features.get(feature, "unknown") == "unknown"
                else "feature_unsupported",
            )


def validate_request(
    request: GenerateRequest, config: ProviderConfig, capabilities: Capabilities
) -> None:
    capabilities.require("text")
    if (
        request.tools
        or (request.tool_choice and request.tool_choice.mode != "none")
        or any(
            isinstance(b, (ToolCallBlock, ToolResultBlock))
            for m in request.messages
            for b in m.content
        )
    ):
        capabilities.require("tools")
    for field in ("max_output_tokens", "temperature", "top_p", "stop"):
        if getattr(request, field) is not None and field not in capabilities.options:
            raise UnsupportedFeatureError(f"Option not supported: {field}")
    for m in request.messages:
        if state := m.provider_state:
            if (state.provider, state.transport, state.model, state.endpoint_id) != (
                config.provider,
                config.transport,
                config.model,
                endpoint_id(config.base_url or ""),
            ):
                raise InvalidRequestError("Conversation state belongs to another connection")
            if state.message_digest != message_digest(m):
                raise InvalidRequestError(
                    "Conversation message changed after native state was recorded"
                )
