from typing import Protocol

from ..capabilities import Capabilities
from ..config import ProviderConfig, endpoint_id
from ..errors import ProtocolError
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


class VisibleBlocks:
    """Stream indices refer to public content, never native hidden/reasoning items."""

    def __init__(self):
        self._indices: dict[tuple, int] = {}

    def index(self, key: tuple) -> int:
        if key not in self._indices:
            self._indices[key] = len(self._indices)
        return self._indices[key]

    def finish(self, message: Message, keys: list[tuple], config: ProviderConfig) -> None:
        if len(keys) != len(message.content) or set(self._indices) - set(keys):
            raise ProtocolError("Stream content differs from final response")
        indexed = [
            (self.index(key), block) for key, block in zip(keys, message.content, strict=True)
        ]
        message.content = [block for _, block in sorted(indexed, key=lambda pair: pair[0])]
        if message.provider_state:
            attach_state(message, config, message.provider_state.payload)
