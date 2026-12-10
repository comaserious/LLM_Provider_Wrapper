"""Registry behavior: one model definition drives runtime and UI without inferred aliases."""

import pytest

from llm_provider_wrapper import ProviderConfig


def test_provider_defaults_are_shared_by_config_factory_and_catalog():
    from examples.playground.catalog import PROVIDERS
    from llm_provider_wrapper.factory import KEY_ENV
    from llm_provider_wrapper.registry import list_providers

    definitions = {p.id: p for p in list_providers()}
    assert definitions["openai"].transports == ("openai_responses", "openai_chat")
    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini")
    assert cfg.base_url == definitions["openai"].base_url == "https://api.openai.com/v1"
    assert KEY_ENV["openai"] == definitions["openai"].key_envs[0] == "OPENAI_API_KEY"
    assert PROVIDERS["openai"]["model"] == definitions["openai"].default_model == "gpt-5.4-mini"


def test_exact_models_and_snapshots_resolve_without_invented_support():
    from llm_provider_wrapper.registry import get_model_profile

    profile = get_model_profile(ProviderConfig(provider="openai", model="gpt-5.4-mini-2026-03-17"))
    assert profile.reasoning.efforts == ("low", "medium", "high", "xhigh")
    assert "json_schema" in profile.output_modes
    assert profile.features["tools"] == "supported"
    unknown = get_model_profile(ProviderConfig(provider="openai", model="gpt-5.4-mini-impostor"))
    assert unknown.reasoning.status == "unknown" and unknown.output_modes == ()
    wrong = get_model_profile(
        ProviderConfig(provider="gemini", model="gemini-3.1-flash-lite", transport="openai_chat")
    )
    assert wrong.output_modes == ()


def test_registry_views_are_isolated_from_mutation():
    from llm_provider_wrapper.registry import get_model_profile, list_providers

    cfg = ProviderConfig(provider="openai", model="gpt-5.4-mini")
    profile = get_model_profile(cfg)
    profile.features["tools"] = "unsupported"
    profile.reasoning.can_disable = False
    assert get_model_profile(cfg).features["tools"] == "supported"
    assert get_model_profile(cfg).reasoning.can_disable is True
    providers = list_providers()
    providers.clear()
    assert len(list_providers()) == 7


def test_custom_local_model_registration_requires_explicit_contract_and_rejects_duplicates():
    from llm_provider_wrapper.registry import (
        ModelProfile,
        get_model_profile,
        register_model_profile,
    )

    profile = ModelProfile(
        id="test-local-structured",
        provider="local",
        models=("test-validated-local",),
        transports=("openai_chat",),
        output_modes=("json_schema",),
        features={"tools": "supported"},
        evidence=("local integration test",),
        validation="custom",
    )
    register_model_profile(profile)
    cfg = ProviderConfig(
        provider="local", model="test-validated-local", base_url="http://localhost/v1"
    )
    assert get_model_profile(cfg).output_modes == ("json_schema",)
    assert get_model_profile(cfg).validation == "custom"
    with pytest.raises(ValueError):
        register_model_profile(profile)
    with pytest.raises(ValueError):
        register_model_profile(profile.model_copy(update={"id": "duplicate-alias"}))


@pytest.mark.parametrize(
    "control",
    [
        {"reasoning_wire": "effort", "reasoning": {"status": "supported"}},
        {
            "reasoning_wire": "thinking_level",
            "reasoning": {"status": "supported", "efforts": ["low"], "on_effort": "low"},
        },
        {
            "reasoning_wire": "effort",
            "reasoning": {
                "status": "supported",
                "efforts": ["low"],
                "on_effort": "low",
                "budget_min": 1024,
            },
        },
    ],
)
def test_inconsistent_custom_reasoning_contract_is_rejected(control):
    from llm_provider_wrapper.registry import ModelProfile

    with pytest.raises(ValueError):
        ModelProfile(
            id="invalid-contract",
            provider="local",
            models=("invalid-model",),
            transports=("openai_chat",),
            **control,
        )


async def test_factory_uses_registered_provider_validation_profile(monkeypatch):
    import llm_provider_wrapper.registry as registry
    from llm_provider_wrapper import GenerateRequest
    from llm_provider_wrapper.client import LLMClient
    from llm_provider_wrapper.errors import UnsupportedFeatureError
    from llm_provider_wrapper.factory import build_adapter

    definition = registry.get_provider_definition("openai").model_dump()
    definition.update(id="test-openai-compatible", validation_profile="openai")
    custom = registry.ProviderDefinition.model_validate(definition)
    monkeypatch.setitem(registry._providers, custom.id, custom)
    config = ProviderConfig(
        provider=custom.id,
        model="gpt-5.4-mini",
        transport="openai_chat",
        base_url="http://localhost/v1",
        api_key="test",
    )
    async with LLMClient(build_adapter(config)) as client:
        with pytest.raises(UnsupportedFeatureError):
            await client.generate(
                GenerateRequest(
                    messages=[{"role": "user", "content": [{"type": "text", "text": "hello"}]}],
                    temperature=0.5,
                )
            )
