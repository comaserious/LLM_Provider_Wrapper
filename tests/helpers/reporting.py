from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from llm_provider_wrapper import UsageSummary


def sanitize(value):
    if isinstance(value, dict):
        return {
            k: "[redacted]"
            if k.lower().replace("-", "_")
            in {
                "authorization",
                "api_key",
                "cookie",
                "set_cookie",
                "account_id",
                "organization_id",
                "project_id",
            }
            else sanitize(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [sanitize(x) for x in value]
    return value


class ScenarioResult(BaseModel):
    status: Literal["passed", "failed", "unsupported", "not_run"]
    reason: str | None = None


class ProbeReport(BaseModel):
    profile_id: str
    provider: str
    model: str
    requested_model: str
    observed_models: list[str] = Field(default_factory=list)
    transport: str
    mode: Literal["replay", "live", "local"]
    usage_origin: Literal["fixture", "api"]
    verified_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    versions: dict[str, str] = Field(default_factory=dict)
    results: dict[str, ScenarioResult] = Field(default_factory=dict)
    usage: UsageSummary
