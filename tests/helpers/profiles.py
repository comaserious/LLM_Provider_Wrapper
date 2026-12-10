import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field

from llm_provider_wrapper import ProviderConfig
from llm_provider_wrapper.models import StrictModel


class ProbeLimits(StrictModel):
    max_attempts: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    timeout_seconds: float = Field(gt=0)


class TestProfile(StrictModel):
    __test__ = False
    id: str
    provider: str
    model: str
    transport: Literal["openai_chat", "openai_responses", "anthropic_messages", "gemini_native"]
    server_profile: str = "generic"
    base_url: str | None = None
    base_url_env: str | None = None
    model_env: str | None = None
    api_key_env: str | None = None
    capabilities: dict[str, Literal["supported", "unsupported", "unknown"]] = Field(
        default_factory=dict
    )
    scenarios: list[str] = Field(default_factory=list)
    versions: dict[str, str] = Field(default_factory=dict)
    limits: ProbeLimits

    def config(self, *, replay=False):
        values = self.model_dump(
            include={"provider", "transport", "server_profile", "capabilities"}
        )
        values["model"] = self.model if replay else os.getenv(self.model_env or "", self.model)
        values["base_url"] = (
            self.base_url if replay else os.getenv(self.base_url_env or "", self.base_url)
        )
        values["api_key"] = "fixture-key" if replay else os.getenv(self.api_key_env or "")
        values["timeout_seconds"] = self.limits.timeout_seconds
        values["default_max_output_tokens"] = self.limits.max_output_tokens
        return ProviderConfig.model_validate(values)


def load_profile(path: Path) -> TestProfile:
    return TestProfile.model_validate(yaml.safe_load(path.read_text()))
