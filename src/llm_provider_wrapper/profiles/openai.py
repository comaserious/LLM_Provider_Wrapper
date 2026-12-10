from ..errors import UnsupportedFeatureError
from ..registry import sampling_policy_for
from .base import ProviderProfile


class OpenAIProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        if sampling_policy_for(config) == "locked" and (
            request.temperature is not None or request.top_p is not None
        ):
            raise UnsupportedFeatureError(
                "Sampling options require a verified configuration for this reasoning model"
            )
