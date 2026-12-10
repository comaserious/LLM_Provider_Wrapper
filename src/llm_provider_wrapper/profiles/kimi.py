from ..errors import UnsupportedFeatureError
from ..registry import sampling_policy_for
from .base import ProviderProfile


class KimiProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        if sampling_policy_for(config) == "fixed_temperature" and request.temperature is not None:
            raise UnsupportedFeatureError("temperature is fixed for this Kimi model")
