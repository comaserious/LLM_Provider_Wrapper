"""Explicit model contracts for compute control; minimal effort never means off.

Only reviewed model aliases/snapshot forms are registered. Native provider_options
remain an escape hatch; common reasoning never guesses for an unknown model/server.
See docs/reasoning.md for evidence and the model onboarding procedure.
"""

import re
from dataclasses import dataclass
from typing import Any, Literal

from .config import ProviderConfig
from .errors import InvalidRequestError, UnsupportedFeatureError
from .models import GenerateRequest, ReasoningEffort, StrictModel


class ReasoningCapabilities(StrictModel):
    status: Literal["supported", "unknown"] = "unknown"
    can_disable: bool = False
    efforts: tuple[ReasoningEffort, ...] = ()
    on_effort: ReasoningEffort | None = None
    budget_min: int | None = None
    budget_max: int | None = None
    default_budget: int | None = None


@dataclass(frozen=True)
class _Policy:
    wire: str
    capabilities: ReasoningCapabilities


_POLICIES: dict[tuple[str, str], _Policy] = {}


def _register(provider, models, wire, *, off=False, efforts=(), default=None, budget=None):
    for model in models:
        _POLICIES[provider, model] = _Policy(
            wire,
            ReasoningCapabilities(
                status="supported",
                can_disable=off,
                efforts=efforts,
                on_effort=default,
                budget_min=budget[0] if budget else None,
                budget_max=budget[1] if budget else None,
                default_budget=budget[2] if budget else None,
            ),
        )


_register(
    "openai",
    ("gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano", "gpt-5.2"),
    "effort",
    off=True,
    efforts=("low", "medium", "high", "xhigh"),
    default="medium",
)
_register(
    "openai", ("gpt-5.1",), "effort", off=True, efforts=("low", "medium", "high"), default="medium"
)
_register(
    "openai",
    ("gpt-5", "gpt-5-mini", "gpt-5-nano"),
    "effort",
    efforts=("minimal", "low", "medium", "high"),
    default="medium",
)
_register(
    "openai",
    ("o1", "o3", "o3-mini", "o4-mini"),
    "effort",
    efforts=("low", "medium", "high"),
    default="medium",
)
_register(
    "grok",
    ("grok-4.7", "grok-4.6"),
    "effort",
    efforts=("low", "medium", "high", "xhigh"),
    default="high",
)
_register("grok", ("grok-4.5",), "effort", efforts=("low", "medium", "high"), default="high")
_register("grok", ("grok-4.3",), "effort", off=True, efforts=("low", "medium"), default="low")
_register(
    "deepseek",
    ("deepseek-flash", "deepseek-v4-pro"),
    "thinking_effort",
    off=True,
    efforts=("low", "high", "max"),
    default="high",
)
_register(
    "kimi",
    ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"),
    "effort",
    efforts=("low", "high", "max"),
    default="max",
)
_register("kimi", ("kimi-k2.5",), "thinking_toggle", off=True)
_register(
    "anthropic",
    ("claude-haiku-5-5",),
    "adaptive",
    off=True,
    efforts=("low", "medium", "high", "xhigh", "max"),
    default="medium",
)
_register(
    "anthropic",
    ("claude-opus-4-6", "claude-sonnet-4-6"),
    "adaptive",
    off=True,
    efforts=("low", "medium", "high", "max"),
    default="high",
)
_register(
    "anthropic",
    ("claude-opus-5-5", "claude-sonnet-5-5"),
    "adaptive",
    efforts=("low", "medium", "high", "xhigh", "max"),
    default="medium",
)
_register(
    "anthropic",
    ("claude-haiku-4-5", "claude-sonnet-4-5", "claude-opus-4-5"),
    "thinking_budget",
    off=True,
    budget=(1024, None, 1024),
)
_register(
    "gemini",
    ("gemini-3.1-flash-lite", "gemini-3.1-flash-lite-preview", "gemini-3-flash-preview"),
    "thinking_level",
    efforts=("minimal", "low", "medium", "high"),
    default="high",
)
_register(
    "gemini",
    ("gemini-3.1-pro-preview",),
    "thinking_level",
    efforts=("low", "medium", "high"),
    default="high",
)
_register(
    "gemini", ("gemini-3-pro-preview",), "thinking_level", efforts=("low", "high"), default="high"
)
_register("gemini", ("gemini-2.5-flash",), "gemini_budget", off=True, budget=(1, 24576, None))
_register(
    "gemini", ("gemini-2.5-flash-lite",), "gemini_budget", off=True, budget=(512, 24576, None)
)
_register("gemini", ("gemini-2.5-pro",), "gemini_budget", budget=(128, 32768, None))


def _policy(config: ProviderConfig) -> _Policy | None:
    transports = {
        "openai": {"openai_chat", "openai_responses"},
        "grok": {"openai_chat", "openai_responses"},
        "deepseek": {"openai_chat"},
        "kimi": {"openai_chat"},
        "anthropic": {"anthropic_messages"},
        "gemini": {"gemini_native"},
    }
    if config.transport not in transports.get(config.provider, set()):
        return None
    for (provider, model), policy in _POLICIES.items():
        if provider != config.provider:
            continue
        snapshot = (
            r"(?:-\d{4}-\d{2}-\d{2})?"
            if provider == "openai"
            else r"(?:-\d{8})?"
            if provider == "anthropic"
            else ""
        )
        if re.fullmatch(re.escape(model) + snapshot, config.model):
            return policy
    return None


def get_reasoning_capabilities(config: ProviderConfig) -> ReasoningCapabilities:
    policy = _policy(config)
    return policy.capabilities.model_copy(deep=True) if policy else ReasoningCapabilities()


def map_reasoning(request: GenerateRequest, config: ProviderConfig) -> dict[str, Any]:
    control = request.reasoning
    if control is None:
        return {}
    native = request.provider_options
    conflicting = {"reasoning", "reasoning_effort", "thinking", "thinking_config", "thinkingConfig"}
    output_config = native.get("output_config")
    if conflicting & native.keys() or (
        isinstance(output_config, dict) and "effort" in output_config
    ):
        raise InvalidRequestError("Common reasoning conflicts with native reasoning options")
    policy = _policy(config)
    if policy is None:
        raise UnsupportedFeatureError(
            "Reasoning controls are not verified for this model/transport", code="reasoning_unknown"
        )
    support = policy.capabilities
    if not control.enabled and not support.can_disable:
        raise UnsupportedFeatureError(
            "This model cannot disable reasoning; select a supported effort instead",
            code="reasoning_off_unsupported",
        )
    if control.effort is not None and control.effort not in support.efforts:
        raise UnsupportedFeatureError(
            "Reasoning effort is not supported by this model", code="reasoning_effort_unsupported"
        )
    budget = control.budget_tokens
    if budget is not None:
        if support.budget_min is None:
            raise UnsupportedFeatureError(
                "This model does not support a reasoning token budget",
                code="reasoning_budget_unsupported",
            )
        if budget < support.budget_min or (
            support.budget_max is not None and budget > support.budget_max
        ):
            raise InvalidRequestError("Reasoning budget is outside the model's supported range")
    effort = control.effort or support.on_effort
    if policy.wire == "effort":
        wire_effort = effort if control.enabled else "none"
        return (
            {"reasoning": {"effort": wire_effort}}
            if config.transport == "openai_responses"
            else {"reasoning_effort": wire_effort}
        )
    if policy.wire in {"thinking_toggle", "thinking_effort"}:
        result: dict[str, Any] = {
            "thinking": {"type": "enabled" if control.enabled else "disabled"}
        }
        if control.enabled and effort is not None:
            result["reasoning_effort"] = effort
        return result
    if policy.wire == "adaptive":
        return (
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
            if control.enabled
            else {"thinking": {"type": "disabled"}}
        )
    if policy.wire == "thinking_budget":
        if not control.enabled:
            return {"thinking": {"type": "disabled"}}
        budget = budget if budget is not None else support.default_budget
        limit = request.max_output_tokens or config.default_max_output_tokens
        if limit is None or budget is None or budget >= limit:
            raise InvalidRequestError("Reasoning budget must be smaller than max_output_tokens")
        if request.tool_choice and request.tool_choice.mode in {"required", "named"}:
            raise UnsupportedFeatureError(
                "Forced tool choice is incompatible with extended thinking"
            )
        return {"thinking": {"type": "enabled", "budget_tokens": budget}}
    if policy.wire == "gemini_budget":
        return {
            "thinking_config": {
                "thinking_budget": (budget if budget is not None else -1) if control.enabled else 0
            }
        }
    return {"thinking_config": {"thinking_level": effort}}
