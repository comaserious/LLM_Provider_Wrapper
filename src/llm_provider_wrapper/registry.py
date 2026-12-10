"""Validated model metadata shared by configuration, adapters and playground.

Returned objects are independent copies. Custom registrations are explicit,
append-only startup actions; a provider-compatible endpoint is not proof of support.
"""

import json
import re
from importlib.resources import files
from typing import TYPE_CHECKING, Literal, cast

from pydantic import Field, model_validator

from .models import ReasoningEffort, StrictModel

if TYPE_CHECKING:
    from .config import ProviderConfig

Transport = Literal["openai_chat", "openai_responses", "anthropic_messages", "gemini_native"]
Support = Literal["supported", "unsupported", "unknown"]
OutputMode = Literal["json_schema", "json_object"]


class ReasoningCapabilities(StrictModel):
    status: Literal["supported", "unknown"] = "unknown"
    can_disable: bool = False
    efforts: tuple[ReasoningEffort, ...] = ()
    on_effort: ReasoningEffort | None = None
    budget_min: int | None = Field(default=None, ge=1, strict=True)
    budget_max: int | None = Field(default=None, ge=1, strict=True)
    default_budget: int | None = Field(default=None, ge=1, strict=True)


class SamplingRule(StrictModel):
    pattern: str
    policy: Literal["locked", "fixed_temperature"]


class ProviderDefinition(StrictModel):
    id: str
    name: str
    default_transport: Transport
    transports: tuple[Transport, ...]
    base_url: str | None
    default_model: str
    validation_profile: Literal["generic", "openai", "deepseek", "kimi"] = "generic"
    key_envs: tuple[str, ...] = ()
    native_options: dict[Transport, tuple[str, ...]] = Field(default_factory=dict)
    sampling_rules: tuple[SamplingRule, ...] = ()
    forbid_combined_sampling: bool = False
    feature_overrides: dict[str, Support] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_default(self):
        if self.default_transport not in self.transports:
            raise ValueError("Default transport must be declared")
        for rule in self.sampling_rules:
            re.compile(rule.pattern)
        return self


class TransportDefinition(StrictModel):
    options: frozenset[str]
    native_options: tuple[str, ...] = ()


class ModelProfile(StrictModel):
    id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    models: tuple[str, ...] = Field(min_length=1)
    transports: tuple[Transport, ...] = Field(min_length=1)
    snapshots: Literal["none", "openai_date", "anthropic_date"] = "none"
    reasoning_wire: (
        Literal[
            "effort",
            "thinking_toggle",
            "thinking_effort",
            "adaptive",
            "thinking_budget",
            "thinking_level",
            "gemini_budget",
        ]
        | None
    ) = None
    reasoning: ReasoningCapabilities = Field(default_factory=ReasoningCapabilities)
    output_modes: tuple[OutputMode, ...] = ()
    output_with_tools: bool = False
    features: dict[str, Support] = Field(default_factory=dict)
    top_p_policy: Literal["never", "thinking_min_095", "nonthinking"] = "never"
    evidence: tuple[str, ...] = ()
    verified_at: str | None = None
    validation: Literal["documented", "replay", "live", "custom", "unknown"] = "unknown"

    @model_validator(mode="after")
    def check_reasoning(self):
        if len(set(self.models)) != len(self.models) or any(not m for m in self.models):
            raise ValueError("Model aliases must be nonempty and unique")
        if (self.reasoning.status == "supported") != bool(self.reasoning_wire):
            raise ValueError("Reasoning support requires a wire strategy")
        if self.reasoning.on_effort and self.reasoning.on_effort not in self.reasoning.efforts:
            raise ValueError("Default on effort must be supported")
        wire = self.reasoning_wire
        if wire:
            allowed = {
                "effort": {"openai_chat", "openai_responses"},
                "thinking_toggle": {"openai_chat"},
                "thinking_effort": {"openai_chat"},
                "adaptive": {"anthropic_messages"},
                "thinking_budget": {"anthropic_messages"},
                "thinking_level": {"gemini_native"},
                "gemini_budget": {"gemini_native"},
            }
            if set(self.transports) - allowed[wire]:
                raise ValueError("Reasoning strategy is incompatible with transport")
            effort_wire = wire in {"effort", "thinking_effort", "adaptive", "thinking_level"}
            if effort_wire and not self.reasoning.on_effort:
                raise ValueError("Reasoning effort strategy requires a default on effort")
            if wire not in {"thinking_budget", "gemini_budget"} and any(
                v is not None
                for v in (
                    self.reasoning.budget_min,
                    self.reasoning.budget_max,
                    self.reasoning.default_budget,
                )
            ):
                raise ValueError("Reasoning strategy does not support a token budget")
            if wire in {"thinking_budget", "gemini_budget"}:
                low, high, default = (
                    self.reasoning.budget_min,
                    self.reasoning.budget_max,
                    self.reasoning.default_budget,
                )
                if low is None or (high is not None and high < low):
                    raise ValueError("Reasoning budget range is invalid")
                if default is not None and (default < low or (high is not None and default > high)):
                    raise ValueError("Default reasoning budget is outside its range")
                if self.reasoning.efforts:
                    raise ValueError("Budget strategy does not support named efforts")
        return self

    def matches(self, model: str) -> bool:
        suffix = {
            "none": "",
            "openai_date": r"(?:-\d{4}-\d{2}-\d{2})?",
            "anthropic_date": r"(?:-\d{8})?",
        }[self.snapshots]
        return any(
            re.fullmatch(re.escape(alias) + suffix, model) is not None for alias in self.models
        )


class _Registry(StrictModel):
    schema_version: Literal[1]
    providers: list[ProviderDefinition]
    transports: dict[Transport, TransportDefinition]
    models: list[ModelProfile]


_data = _Registry.model_validate(
    json.loads(files(__package__).joinpath("registry.json").read_text())
)
_providers = {p.id: p for p in _data.providers}
_models: list[ModelProfile] = []


def list_providers() -> list[ProviderDefinition]:
    return [p.model_copy(deep=True) for p in _providers.values()]


def get_provider_definition(provider: str) -> ProviderDefinition | None:
    value = _providers.get(provider)
    return value.model_copy(deep=True) if value else None


def get_transport_definition(transport: Transport | None) -> TransportDefinition:
    if transport is None:
        raise ValueError("Resolved transport required")
    return _data.transports[transport].model_copy(deep=True)


def register_model_profile(profile: ModelProfile) -> None:
    profile = ModelProfile.model_validate(profile.model_dump())
    provider = _providers.get(profile.provider)
    if provider is None or set(profile.transports) - set(provider.transports):
        raise ValueError("Model provider/transport is not registered")
    for existing in _models:
        if (
            profile.id == existing.id
            or (
                profile.provider == existing.provider
                and any(existing.matches(alias) for alias in profile.models)
            )
            or (
                profile.provider == existing.provider
                and any(profile.matches(alias) for alias in existing.models)
            )
        ):
            raise ValueError("Duplicate model profile or overlapping alias")
    _models.append(profile.model_copy(deep=True))


for _profile in _data.models:
    register_model_profile(_profile)


def list_model_profiles(provider: str | None = None) -> list[ModelProfile]:
    return [p.model_copy(deep=True) for p in _models if provider is None or p.provider == provider]


def get_model_profile(config: "ProviderConfig") -> ModelProfile:
    for profile in _models:
        if (
            profile.provider == config.provider
            and config.transport in profile.transports
            and profile.matches(config.model)
        ):
            return profile.model_copy(deep=True)
    return ModelProfile(
        id="unknown",
        provider=config.provider,
        models=(config.model,),
        transports=(cast(Transport, config.transport),),
    )


def sampling_policy_for(config: "ProviderConfig") -> str | None:
    provider = _providers.get(config.provider)
    if provider:
        for rule in provider.sampling_rules:
            if re.search(rule.pattern, config.model):
                return rule.policy
    return None
