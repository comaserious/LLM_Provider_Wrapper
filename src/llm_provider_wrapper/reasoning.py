"""Explicit model contracts for compute control; minimal effort never means off.

Only reviewed model aliases/snapshot forms are registered. Native provider_options
remain an escape hatch; common reasoning never guesses for an unknown model/server.
See docs/reasoning.md for evidence and the model onboarding procedure.
"""

from typing import Any

from .config import ProviderConfig
from .errors import InvalidRequestError, UnsupportedFeatureError
from .models import GenerateRequest
from .registry import ReasoningCapabilities, get_model_profile


def get_reasoning_capabilities(config: ProviderConfig) -> ReasoningCapabilities:
    return get_model_profile(config).reasoning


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
    policy = get_model_profile(config)
    if policy.reasoning.status != "supported":
        raise UnsupportedFeatureError(
            "Reasoning controls are not verified for this model/transport", code="reasoning_unknown"
        )
    support = policy.reasoning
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
    if policy.reasoning_wire == "effort":
        wire_effort = effort if control.enabled else "none"
        return (
            {"reasoning": {"effort": wire_effort}}
            if config.transport == "openai_responses"
            else {"reasoning_effort": wire_effort}
        )
    if policy.reasoning_wire in {"thinking_toggle", "thinking_effort"}:
        result: dict[str, Any] = {
            "thinking": {"type": "enabled" if control.enabled else "disabled"}
        }
        if control.enabled and effort is not None:
            result["reasoning_effort"] = effort
        return result
    if policy.reasoning_wire == "adaptive":
        return (
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
            if control.enabled
            else {"thinking": {"type": "disabled"}}
        )
    if policy.reasoning_wire == "thinking_budget":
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
    if policy.reasoning_wire == "gemini_budget":
        return {
            "thinking_config": {
                "thinking_budget": (budget if budget is not None else -1) if control.enabled else 0
            }
        }
    return {"thinking_config": {"thinking_level": effort}}
