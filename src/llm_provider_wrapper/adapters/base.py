from typing import Protocol

from ..capabilities import Capabilities
from ..config import ProviderConfig, endpoint_id
from ..models import ContinuationState, GenerateRequest, GenerateResponse, Message, message_digest
from ..stream import LLMStream


class ProviderAdapter(Protocol):
    config: ProviderConfig
    capabilities: Capabilities

    async def generate(self, request: GenerateRequest) -> GenerateResponse: ...
    def stream(self, request: GenerateRequest) -> LLMStream: ...
    async def aclose(self) -> None: ...


def attach_state(message: Message, config: ProviderConfig, payload: dict) -> None:
    message.provider_state = ContinuationState(
        provider=config.provider,
        transport=config.transport or "",
        model=config.model,
        endpoint_id=endpoint_id(config.base_url or ""),
        message_digest=message_digest(message),
        payload=payload,
    )
