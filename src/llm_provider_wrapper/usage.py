from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

Completeness = Literal["complete", "partial", "unavailable"]
TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
)


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cache_read_tokens: int | None = Field(default=None, ge=0)
    cache_write_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    source: Literal["reported", "estimated", "unavailable"] = "unavailable"
    completeness: Completeness = "unavailable"
    provider_usage: dict[str, JsonValue] = Field(default_factory=dict)


class AttemptRecord(BaseModel):
    model_config = ConfigDict(frozen=True)
    attempt_id: str
    call_id: str
    run_id: str | None
    provider: str
    model: str
    status: Literal["succeeded", "failed", "cancelled"]
    usage: TokenUsage
    recording_status: Literal["not_requested", "recorded", "failed"] = "not_requested"


class UsageSummary(BaseModel):
    totals: TokenUsage
    observed_counts: dict[str, int]
    attempt_count: int
    unknown_usage_attempt_count: int
    completeness: Completeness
    by_provider_model: dict[str, dict[str, TokenUsage]]


class UsageAccumulator:
    """Run-scoped in-memory ledger. Applications own persistence and retention."""

    def __init__(self) -> None:
        self._attempts: dict[str, AttemptRecord] = {}

    def record(self, attempt: AttemptRecord) -> None:
        self._attempts[attempt.attempt_id] = attempt

    def summary(self, *, run_id: str | None = None) -> UsageSummary:
        records = [r for r in self._attempts.values() if run_id is None or r.run_id == run_id]
        counts = {f: sum(getattr(r.usage, f) is not None for r in records) for f in TOKEN_FIELDS}

        def aggregate(items: list[AttemptRecord]) -> TokenUsage:
            values = {
                f: [getattr(r.usage, f) for r in items if getattr(r.usage, f) is not None]
                for f in TOKEN_FIELDS
            }
            known = any(values.values())
            complete = bool(items) and all(r.usage.completeness == "complete" for r in items)
            return TokenUsage.model_validate(
                {
                    **{f: sum(v) if v else None for f, v in values.items()},
                    "source": "reported" if known else "unavailable",
                    "completeness": "complete"
                    if complete
                    else "partial"
                    if known
                    else "unavailable",
                }
            )

        totals = aggregate(records)
        groups: dict[str, dict[str, TokenUsage]] = {}
        for r in records:
            groups.setdefault(r.provider, {})[r.model] = aggregate(
                [x for x in records if x.provider == r.provider and x.model == r.model]
            )
        return UsageSummary(
            totals=totals,
            observed_counts=counts,
            attempt_count=len(records),
            unknown_usage_attempt_count=sum(r.usage.total_tokens is None for r in records),
            completeness=totals.completeness,
            by_provider_model=groups,
        )
