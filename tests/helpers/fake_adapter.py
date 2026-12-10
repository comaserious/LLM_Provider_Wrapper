from llm_provider_wrapper import GenerateResponse, Message, TextBlock, TokenUsage
from llm_provider_wrapper.capabilities import Capabilities
from llm_provider_wrapper.config import ProviderConfig
from llm_provider_wrapper.stream import LLMStream, ResponseCompleted, ResponseStarted, TextDelta


def reply(text="ok", input_tokens=None, output_tokens=None):
    usage = TokenUsage()
    if input_tokens is not None and output_tokens is not None:
        usage = TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            source="reported",
            completeness="complete",
        )
    return GenerateResponse(
        provider="local",
        model="m",
        message=Message(role="assistant", content=[TextBlock(text=text)]),
        usage=usage,
    )


class FakeAdapter:
    def __init__(self, responses, config=None):
        self.responses = list(responses)
        self.config = config or ProviderConfig(
            provider="local", model="m", base_url="http://localhost/v1"
        )
        self.capabilities = Capabilities(
            features={"text": "supported", "stream": "supported", "tools": "supported"}
        )
        self.requests = []
        self.close_count = 0
        self.stream_closed = 0

    async def generate(self, request):
        self.requests.append(request)
        value = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(value, Exception):
            raise value
        return value.model_copy(deep=True)

    def stream(self, request):
        async def events():
            response = await self.generate(request)
            try:
                yield ResponseStarted()
                yield TextDelta(text=response.text)
                yield ResponseCompleted(response=response)
            finally:
                self.stream_closed += 1

        return LLMStream(events())

    async def aclose(self):
        self.close_count += 1
