from ..errors import UnsupportedFeatureError
from .base import ProviderProfile


class DeepSeekProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        thinking = self.native_options(request, config).get("thinking")
        enabled = not (isinstance(thinking, dict) and thinking.get("type") == "disabled")
        if enabled and request.temperature is not None:
            raise UnsupportedFeatureError("temperature has no effect in DeepSeek thinking mode")
        if request.top_p is not None:
            allowed = (config.model == "deepseek-flash" and enabled and request.top_p >= 0.95) or (
                config.model == "deepseek-v4-pro" and not enabled
            )
            if not allowed:
                raise UnsupportedFeatureError("top_p is ignored or clamped for this DeepSeek mode")
