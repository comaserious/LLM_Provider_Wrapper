from ..errors import UnsupportedFeatureError
from ..registry import get_model_profile
from .base import ProviderProfile


class DeepSeekProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        thinking = self.native_options(request, config).get("thinking")
        enabled = not (isinstance(thinking, dict) and thinking.get("type") == "disabled")
        if enabled and request.temperature is not None:
            raise UnsupportedFeatureError("temperature has no effect in DeepSeek thinking mode")
        if request.top_p is not None:
            policy = get_model_profile(config).top_p_policy
            allowed = (policy == "thinking_min_095" and enabled and request.top_p >= 0.95) or (
                policy == "nonthinking" and not enabled
            )
            if not allowed:
                raise UnsupportedFeatureError("top_p is ignored or clamped for this DeepSeek mode")
