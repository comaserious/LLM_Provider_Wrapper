from ..errors import UnsupportedFeatureError
from ..registry import get_provider_definition, sampling_policy_for
from .base import ProviderProfile


class AnthropicProfile(ProviderProfile):
    def validate_options(self, request, config):
        super().validate_options(request, config)
        provider = get_provider_definition(config.provider)
        if (
            provider
            and provider.forbid_combined_sampling
            and request.temperature is not None
            and request.top_p is not None
        ):
            raise UnsupportedFeatureError("Anthropic sampling options cannot be combined")
        if sampling_policy_for(config) == "locked" and (
            request.temperature is not None or request.top_p is not None
        ):
            raise UnsupportedFeatureError(
                "Sampling controls require a verified model configuration"
            )
        thinking = self.native_options(request, config).get("thinking")
        if isinstance(thinking, dict) and thinking.get("type") in {"enabled", "adaptive"}:
            if request.temperature is not None and request.temperature != 1:
                raise UnsupportedFeatureError("temperature must remain 1 while Claude thinks")
            if request.top_p is not None and request.top_p < 0.95:
                raise UnsupportedFeatureError("top_p must be at least 0.95 while Claude thinks")
