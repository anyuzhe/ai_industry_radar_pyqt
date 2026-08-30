from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import AppConfig, ConfigError
from app.core.paths import PROJECT_ROOT
from app.core.secrets import get_secret
from app.domain.models import LLMRequest, LLMResponse
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMProvider, ProviderError
from app.llm.codex_cli_provider import CodexCLIProvider
from app.llm.gemini import GeminiProvider
from app.llm.mock_provider import MockProvider
from app.llm.ollama_provider import OllamaProvider
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.llm.openai_responses import OpenAIResponsesProvider
from app.llm.speed import resolve_model_speed


@dataclass(frozen=True)
class ResolvedRoute:
    route: str
    provider_name: str
    model: str
    provider: LLMProvider
    used_fallback: bool = False


class LLMRegistry:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    @staticmethod
    def _env_value(config: dict[str, Any], key: str, default: str = "") -> str:
        env_name = str(config.get(key, ""))
        return os.getenv(env_name, default) if env_name else default

    @staticmethod
    def _secret_value(config: dict[str, Any], key: str) -> str:
        secret_name = str(config.get(key, ""))
        return get_secret(secret_name) if secret_name else ""

    def _codex_executable(self, config: dict[str, Any]) -> str:
        return (
            self._env_value(config, "executable_env")
            or str(config.get("executable") or "").strip()
            or "codex"
        )

    @staticmethod
    def _codex_executable_available(executable: str) -> bool:
        candidate = Path(executable).expanduser()
        if candidate.is_absolute() or candidate.parent != Path("."):
            if not candidate.is_absolute():
                candidate = PROJECT_ROOT / candidate
            return candidate.exists() and candidate.is_file() and os.access(candidate, os.X_OK)
        return shutil.which(executable) is not None

    def _build_provider(self, provider_name: str, model: str) -> LLMProvider:
        cfg = self.config.provider(provider_name)
        speed = resolve_model_speed(self.config.models)
        timeout = speed.timeout_seconds
        raw_model_cfg = (cfg.get("models") or {}).get(model, {})
        model_cfg = dict(raw_model_cfg) if isinstance(raw_model_cfg, dict) else {}
        model_cfg["reasoning_effort"] = speed.reasoning_effort
        provider_type = cfg.get("type")
        if provider_type == "mock":
            return MockProvider(model_cfg)
        if provider_type == "codex_cli":
            configured_working_dir = cfg.get("working_dir")
            working_dir = Path(str(configured_working_dir)).expanduser() if configured_working_dir else PROJECT_ROOT
            if not working_dir.is_absolute():
                working_dir = PROJECT_ROOT / working_dir
            return CodexCLIProvider(
                executable=self._codex_executable(cfg),
                model=str(cfg.get("model") or "") or None,
                working_dir=working_dir,
                model_config=model_cfg,
                timeout=cfg.get("timeout", timeout),
                provider_name=provider_name,
            )
        base_url = self._env_value(cfg, "base_url_env")
        api_key = self._secret_value(cfg, "api_key_env")
        if provider_type != "ollama" and not api_key:
            raise ProviderError(f"{provider_name} 未配置 API Key")
        if not base_url:
            raise ProviderError(f"{provider_name} 未配置 Base URL")
        if provider_type == "openai_compatible":
            return OpenAICompatibleProvider(
                provider_name, base_url, api_key, model_cfg, timeout=timeout
            )
        if provider_type == "openai_responses":
            return OpenAIResponsesProvider(base_url, api_key, model_cfg, timeout=timeout)
        if provider_type == "gemini":
            return GeminiProvider(base_url, api_key, model_cfg, timeout=timeout)
        if provider_type == "anthropic":
            return AnthropicProvider(base_url, api_key, model_cfg, timeout=timeout)
        if provider_type == "ollama":
            return OllamaProvider(base_url, model_cfg, timeout=timeout)
        raise ConfigError(f"不支持的 provider type: {provider_type}")

    def _apply_speed_profile(self, request: LLMRequest) -> LLMRequest:
        speed = resolve_model_speed(self.config.models)
        metadata = {
            **request.metadata,
            "model_speed_profile": speed.name,
            "reasoning_effort": speed.reasoning_effort,
        }
        return request.model_copy(update={
            "max_output_tokens": min(request.max_output_tokens, speed.max_output_tokens),
            "metadata": metadata,
        })

    def resolve(self, route_name: str, force_demo: bool = False) -> ResolvedRoute:
        requested_route = route_name
        allow_mock = self.config.demo_mode or requested_route == "demo"
        current = "demo" if force_demo else requested_route
        visited: set[str] = set()
        failures: list[str] = []
        first = current
        while current and current not in visited:
            visited.add(current)
            route_cfg = self.config.route(current)
            provider_name = str(route_cfg["provider"])
            model = str(route_cfg["model"])
            fallback = str(route_cfg.get("fallback", ""))
            provider_cfg = self.config.provider(provider_name)
            is_mock = provider_name == "mock" or provider_cfg.get("type") == "mock"
            enabled = bool(provider_cfg.get("enabled", False)) or is_mock
            if is_mock and not allow_mock:
                failures.append(
                    f"{current}: 非 DEMO 模式禁止真实路由回退到 Mock 模型；"
                    "如需演示请显式请求 demo 路由"
                )
                current = fallback
                continue
            try:
                if not enabled:
                    raise ProviderError(f"{provider_name} 在 models.yaml 中未启用")
                provider = self._build_provider(provider_name, model)
                return ResolvedRoute(
                    route=current,
                    provider_name=provider_name,
                    model=model,
                    provider=provider,
                    used_fallback=current != first,
                )
            except (ProviderError, ConfigError) as exc:
                failures.append(f"{current}: {exc}")
                current = fallback
        detail = "；".join(failures) or "没有可用路由"
        raise ProviderError(f"路由 {first} 及其 fallback 均不可用：{detail}")

    def generate(self, route_name: str, request: LLMRequest,
                 force_demo: bool = False) -> LLMResponse:
        """Call the configured route and continue down its fallback chain on runtime failure.

        Resolution-time fallback (disabled provider or missing key) is not enough for a
        production workflow: endpoints can also time out, reject a preview model, or
        temporarily return 5xx.  Each fallback is attempted once and the successful
        response records the path taken for the audit ledger.
        """
        request = self._apply_speed_profile(request)
        requested_route = route_name
        allow_mock = self.config.demo_mode or requested_route == "demo"
        current = "demo" if force_demo else requested_route
        visited: set[str] = set()
        failures: list[str] = []
        first = current
        while current and current not in visited:
            visited.add(current)
            route_cfg = self.config.route(current)
            provider_name = str(route_cfg["provider"])
            model = str(route_cfg["model"])
            fallback = str(route_cfg.get("fallback", ""))
            provider_cfg = self.config.provider(provider_name)
            is_mock = provider_name == "mock" or provider_cfg.get("type") == "mock"
            enabled = bool(provider_cfg.get("enabled", False)) or is_mock
            if is_mock and not allow_mock:
                failures.append(
                    f"{current}: 非 DEMO 模式禁止真实路由回退到 Mock 模型；"
                    "如需演示请显式请求 demo 路由"
                )
                current = fallback
                continue
            if not enabled:
                failures.append(f"{current}: {provider_name} 未启用")
                current = fallback
                continue
            try:
                provider = self._build_provider(provider_name, model)
                response = provider.generate(model, request)
                if current != first or failures:
                    response.raw = {
                        **response.raw,
                        "fallback": True,
                        "requested_route": first,
                        "resolved_route": current,
                        "fallback_failures": failures,
                    }
                return response
            except (ProviderError, ConfigError, OSError, ValueError) as exc:
                failures.append(f"{current}: {exc}")
                current = fallback
        detail = "；".join(failures) or "没有可用路由"
        raise ProviderError(f"路由 {first} 及其 fallback 均调用失败：{detail}")

    def status_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name, cfg in self.config.models.get("providers", {}).items():
            enabled = bool(cfg.get("enabled", False)) or name == "mock"
            provider_type = str(cfg.get("type", ""))
            key_env = str(cfg.get("api_key_env", ""))
            base_env = str(cfg.get("base_url_env", ""))
            local_auth = provider_type in {"mock", "ollama", "codex_cli"}
            key_present = True if local_auth else bool(get_secret(key_env))
            base_present = (
                True if provider_type in {"mock", "codex_cli"} else bool(os.getenv(base_env, ""))
            )
            executable_present = (
                self._codex_executable_available(self._codex_executable(cfg))
                if provider_type == "codex_cli"
                else True
            )
            rows.append({
                "provider": name,
                "type": cfg.get("type", ""),
                "enabled": enabled,
                "key_present": key_present,
                "base_present": base_present,
                "executable_present": executable_present,
                "models": ", ".join((cfg.get("models") or {}).keys()),
                "ready": enabled and key_present and base_present and executable_present,
            })
        return rows
