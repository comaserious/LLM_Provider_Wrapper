from ..errors import UnsupportedFeatureError
from .base import ProviderProfile


class KimiProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        if config.model.startswith(("kimi-k3", "kimi-k2.5")) and request.temperature is not None:
            raise UnsupportedFeatureError("temperature is fixed for this Kimi model")
