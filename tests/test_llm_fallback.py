from __future__ import annotations


import pytest

from app.domain.models import LLMMessage, LLMRequest
from app.llm.base import LLMProvider, ProviderError
from app.llm.registry import LLMRegistry


class FailingProvider(LLMProvider):
    name = "failing"

    def generate(self, model: str, request: LLMRequest):
        raise ProviderError("synthetic timeout")


def _configure_synthetic_live_to_demo_fallback(app_context) -> None:
    """Keep fallback tests independent from the shipped route profile."""
    app_context.config.models["routes"]["cheap"] = {
        "provider": "deepseek",
        "model": "deepseek-v4-pro",
        "fallback": "demo",
    }


def test_runtime_failure_falls_back_to_demo(monkeypatch, app_context) -> None:
    _configure_synthetic_live_to_demo_fallback(app_context)
    registry = LLMRegistry(app_context.config)
    app_context.config.models["providers"]["deepseek"]["enabled"] = True
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://invalid.example")
    original = registry._build_provider

    def build(provider_name: str, model: str):
        if provider_name == "deepseek":
            return FailingProvider()
        return original(provider_name, model)

    monkeypatch.setattr(registry, "_build_provider", build)
    response = registry.generate(
        "cheap",
        LLMRequest(messages=[LLMMessage(role="user", content="test")], metadata={"agent_id": "demo"}),
    )
    assert response.provider == "mock"
    assert response.raw["fallback"] is True
    assert response.raw["requested_route"] == "cheap"
    assert response.raw["resolved_route"] == "demo"
    assert any("synthetic timeout" in item for item in response.raw["fallback_failures"])


def test_non_demo_runtime_failure_never_falls_back_to_mock(
    monkeypatch, app_context
) -> None:
    _configure_synthetic_live_to_demo_fallback(app_context)
    registry = LLMRegistry(app_context.config)
    app_context.config.data["app"]["demo_mode"] = False
    app_context.config.models["providers"]["deepseek"]["enabled"] = True
    built: list[str] = []

    def build(provider_name: str, model: str):
        del model
        built.append(provider_name)
        return FailingProvider()

    monkeypatch.setattr(registry, "_build_provider", build)
    with pytest.raises(ProviderError, match="禁止真实路由回退到 Mock 模型"):
        registry.generate(
            "cheap",
            LLMRequest(messages=[LLMMessage(role="user", content="test")]),
        )

    # The mock provider is rejected before construction, so no synthetic output
    # can be mistaken for a production model response.
    assert built == ["deepseek"]


def test_non_demo_resolve_rejects_mock_fallback_but_explicit_demo_is_allowed(
    app_context,
) -> None:
    _configure_synthetic_live_to_demo_fallback(app_context)
    registry = LLMRegistry(app_context.config)
    app_context.config.data["app"]["demo_mode"] = False

    with pytest.raises(ProviderError, match="禁止真实路由回退到 Mock 模型"):
        registry.resolve("cheap")

    resolved = registry.resolve("demo")
    response = registry.generate(
        "demo", LLMRequest(messages=[LLMMessage(role="user", content="explicit demo")])
    )
    assert resolved.provider_name == "mock"
    assert response.provider == "mock"


def test_non_demo_force_demo_flag_cannot_bypass_explicit_route_rule(app_context) -> None:
    registry = LLMRegistry(app_context.config)
    app_context.config.data["app"]["demo_mode"] = False

    with pytest.raises(ProviderError, match="禁止真实路由回退到 Mock 模型"):
        registry.generate(
            "cheap",
            LLMRequest(messages=[LLMMessage(role="user", content="test")]),
            force_demo=True,
        )


def test_non_demo_rejects_aliased_mock_provider(app_context) -> None:
    registry = LLMRegistry(app_context.config)
    app_context.config.data["app"]["demo_mode"] = False
    app_context.config.models["providers"]["synthetic_alias"] = {
        "type": "mock",
        "enabled": True,
        "models": {"synthetic": {}},
    }
    app_context.config.models["routes"]["synthetic_alias"] = {
        "provider": "synthetic_alias",
        "model": "synthetic",
    }

    with pytest.raises(ProviderError, match="禁止真实路由回退到 Mock 模型"):
        registry.generate(
            "synthetic_alias",
            LLMRequest(messages=[LLMMessage(role="user", content="test")]),
        )
