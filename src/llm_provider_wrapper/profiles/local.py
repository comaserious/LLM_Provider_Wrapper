from .base import ProviderProfile

SERVER_PROFILES = {"generic", "ollama", "vllm", "lmstudio"}


class LocalProfile(ProviderProfile):
    """Server identity alone never implies tools or a model capability."""
