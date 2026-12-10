from ..errors import UnsupportedFeatureError
from .base import ProviderProfile


class AnthropicProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        if request.temperature is not None and request.top_p is not None:
            raise UnsupportedFeatureError("Anthropic sampling options cannot be combined")
        if any(x in config.model for x in ("-4-7", "-5-")) and (
            request.temperature is not None or request.top_p is not None
        ):
            raise UnsupportedFeatureError(
                "Sampling controls require a verified model configuration"
            )
