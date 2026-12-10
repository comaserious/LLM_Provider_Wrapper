from ..errors import UnsupportedFeatureError
from .base import ProviderProfile


class OpenAIProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        if config.model.startswith(("gpt-5", "o1", "o3", "o4")) and (
            request.temperature is not None or request.top_p is not None
        ):
            raise UnsupportedFeatureError(
                "Sampling options require a verified configuration for this reasoning model"
            )
