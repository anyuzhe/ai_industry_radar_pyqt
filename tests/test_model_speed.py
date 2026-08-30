from __future__ import annotations

import json

import httpx

from app.agents.definitions import load_agent_definitions
from app.agents.runner import AgentRunner
from app.domain.models import LLMMessage, LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.ollama_provider import OllamaProvider
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.llm.openai_responses import OpenAIResponsesProvider
from app.llm.registry import LLMRegistry
from app.llm.speed import resolve_model_speed


class _Response:
    def __init__(self, body: dict) -> None:
        self._body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._body


class _Client:
    requests: list[dict] = []
    response_body: dict = {}
    timeout: float | None = None

    def __init__(self, *args, **kwargs) -> None:
        del args
        self.__class__.timeout = kwargs.get("timeout")

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        del args

    def post(self, url: str, **kwargs):
        self.__class__.requests.append({"url": url, **kwargs})
        return _Response(self.__class__.response_body)


class _CapturingRegistry:
    def __init__(self) -> None:
        self.request: LLMRequest | None = None

    def generate(
        self, route_name: str, request: LLMRequest, force_demo: bool = False
    ) -> LLMResponse:
        del route_name, force_demo
        self.request = request
        return LLMResponse(
            text='{"summary":"ok"}',
            json_data={
                "summary": "ok",
                "facts": [],
                "unknowns": [],
                "confidence": 70,
            },
            provider="capture",
            model="capture-model",
        )


class _FailingCaptureProvider(LLMProvider):
    name = "failing"

    def __init__(self, requests: list[LLMRequest]) -> None:
        self.requests = requests

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        del model
        self.requests.append(request)
        raise ProviderError("speed-test timeout")


class _SuccessfulCaptureProvider(LLMProvider):
    name = "mock"

    def __init__(self, requests: list[LLMRequest]) -> None:
        self.requests = requests

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(
            text='{"summary":"fallback"}',
            json_data={"summary": "fallback"},
            provider=self.name,
            model=model,
        )


def test_fast_is_default_and_old_configs_remain_supported(app_context) -> None:
    configured = resolve_model_speed(app_context.config.models)
    legacy = resolve_model_speed({"providers": {}, "routes": {}})

    assert configured.name == "fast"
    assert configured.max_output_tokens == 1600
    assert configured.timeout_seconds == 75
    assert configured.reasoning_effort == "low"
    assert legacy == configured


def test_custom_speed_profile_is_bounded_and_configurable() -> None:
    profile = resolve_model_speed({
        "speed": {
            "profile": "desk",
            "profiles": {
                "desk": {
                    "max_output_tokens": 900,
                    "timeout_seconds": 45,
                    "reasoning_effort": "minimal",
                }
            },
        }
    })

    assert profile.name == "desk"
    assert profile.max_output_tokens == 900
    assert profile.timeout_seconds == 45
    assert profile.reasoning_effort == "minimal"


def test_agent_runner_builds_fast_request(app_context) -> None:
    registry = _CapturingRegistry()
    runner = AgentRunner(app_context.config, app_context.db, registry)  # type: ignore[arg-type]
    definition = load_agent_definitions(app_context.config)[0]

    result = runner.run(definition, "MODEL-SPEED-TEST", {})

    assert result.status == "完成"
    assert registry.request is not None
    assert registry.request.max_output_tokens == 1600
    assert registry.request.metadata["model_speed_profile"] == "fast"
    assert registry.request.metadata["reasoning_effort"] == "low"


def test_intelligence_director_request_requires_explicit_admission(app_context) -> None:
    registry = _CapturingRegistry()
    runner = AgentRunner(app_context.config, app_context.db, registry)  # type: ignore[arg-type]
    definition = next(
        item for item in load_agent_definitions(app_context.config)
        if item.id == "intelligence_director"
    )

    runner.run(definition, "DIRECTOR-SCHEMA-TEST", {})

    assert registry.request is not None
    assert "admitted" in registry.request.response_schema["required"]
    assert registry.request.response_schema["properties"]["admitted"] == {
        "type": "boolean"
    }


def test_agent_runner_rejects_non_schema_model_output(app_context) -> None:
    registry = _CapturingRegistry()

    def invalid_generate(*_args, **_kwargs):
        return LLMResponse(
            text="plain text",
            json_data={},
            provider="capture",
            model="capture-model",
        )

    registry.generate = invalid_generate  # type: ignore[method-assign]
    runner = AgentRunner(app_context.config, app_context.db, registry)  # type: ignore[arg-type]
    definition = load_agent_definitions(app_context.config)[0]

    result = runner.run(definition, "INVALID-SCHEMA-TEST", {})

    assert result.status == "失败"
    assert "结构化 JSON" in result.error


def test_fallback_chain_keeps_the_same_fast_request(app_context, monkeypatch) -> None:
    registry = LLMRegistry(app_context.config)
    app_context.config.models["providers"]["deepseek"]["enabled"] = True
    app_context.config.models["providers"]["kimi"]["enabled"] = True
    app_context.config.models["routes"]["speed_primary"] = {
        "provider": "deepseek",
        "model": "deepseek-v4-pro",
        "fallback": "speed_fallback",
    }
    app_context.config.models["routes"]["speed_fallback"] = {
        "provider": "kimi",
        "model": "kimi-k3",
    }
    first_requests: list[LLMRequest] = []
    fallback_requests: list[LLMRequest] = []

    def build(provider_name: str, model: str):
        del model
        if provider_name == "deepseek":
            return _FailingCaptureProvider(first_requests)
        return _SuccessfulCaptureProvider(fallback_requests)

    monkeypatch.setattr(registry, "_build_provider", build)
    response = registry.generate(
        "speed_primary",
        LLMRequest(
            messages=[LLMMessage(role="user", content="test")],
            max_output_tokens=9000,
            metadata={"reasoning_effort": "high"},
        ),
    )

    assert response.raw["fallback"] is True
    assert len(first_requests) == len(fallback_requests) == 1
    assert first_requests[0] is fallback_requests[0]
    assert first_requests[0].max_output_tokens == 1600
    assert first_requests[0].metadata["reasoning_effort"] == "low"


def test_registry_applies_fast_timeout_to_remote_provider(app_context, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")
    registry = LLMRegistry(app_context.config)

    provider = registry._build_provider("openai", "gpt-5.5-pro")

    assert isinstance(provider, OpenAIResponsesProvider)
    assert provider.timeout == 75
    assert provider.model_config["reasoning_effort"] == "low"


def test_openai_and_ollama_payloads_honor_fast_limits(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "Client", _Client)
    request = LLMRequest(
        messages=[LLMMessage(role="user", content="test")],
        max_output_tokens=1600,
        metadata={"reasoning_effort": "low"},
    )

    _Client.requests = []
    _Client.response_body = {"output_text": json.dumps({"summary": "ok"}), "usage": {}}
    OpenAIResponsesProvider(
        "https://example.test/v1",
        "key",
        {"reasoning_effort": "high"},
        timeout=75,
    ).generate("gpt-test", request)
    openai_payload = _Client.requests[0]["json"]
    assert openai_payload["max_output_tokens"] == 1600
    assert openai_payload["reasoning"] == {"effort": "low"}
    assert _Client.timeout == 75

    _Client.requests = []
    _Client.response_body = {"message": {"content": json.dumps({"summary": "ok"})}}
    OllamaProvider("https://example.test", timeout=75).generate("local-test", request)
    ollama_payload = _Client.requests[0]["json"]
    assert ollama_payload["options"]["num_predict"] == 1600


def test_deepseek_and_kimi_payloads_apply_fast_reasoning(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "Client", _Client)
    _Client.response_body = {
        "choices": [{"message": {"content": '{"summary":"ok"}'}}],
        "usage": {},
    }
    request = LLMRequest(
        messages=[LLMMessage(role="user", content="test")],
        max_output_tokens=1600,
        metadata={"reasoning_effort": "low"},
    )

    _Client.requests = []
    OpenAICompatibleProvider(
        "deepseek", "https://example.test", "key", timeout=75
    ).generate("deepseek-v4-pro", request)
    deepseek_payload = _Client.requests[0]["json"]
    assert deepseek_payload["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in deepseek_payload

    _Client.requests = []
    OpenAICompatibleProvider(
        "kimi", "https://example.test/v1", "key", timeout=75
    ).generate("kimi-k3", request)
    kimi_payload = _Client.requests[0]["json"]
    assert kimi_payload["thinking"] == {"type": "disabled"}
    assert kimi_payload["temperature"] == 0.6


def test_deepseek_and_kimi_payloads_apply_thorough_reasoning(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "Client", _Client)
    _Client.response_body = {
        "choices": [{"message": {"content": '{"summary":"ok"}'}}],
        "usage": {},
    }
    request = LLMRequest(
        messages=[LLMMessage(role="user", content="test")],
        metadata={"reasoning_effort": "high"},
    )

    _Client.requests = []
    OpenAICompatibleProvider(
        "deepseek", "https://example.test", "key"
    ).generate("deepseek-v4-pro", request)
    deepseek_payload = _Client.requests[0]["json"]
    assert deepseek_payload["thinking"] == {"type": "enabled"}
    assert deepseek_payload["reasoning_effort"] == "high"

    _Client.requests = []
    OpenAICompatibleProvider(
        "kimi", "https://example.test/v1", "key"
    ).generate("kimi-k3", request)
    kimi_payload = _Client.requests[0]["json"]
    assert kimi_payload["thinking"] == {"type": "enabled"}
    assert kimi_payload["temperature"] == 1.0
