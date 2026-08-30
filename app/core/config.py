from __future__ import annotations

import copy
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from app.core.env import load_env_file
from app.core.paths import CONFIG_DIR, PROJECT_ROOT, project_path


class ConfigError(RuntimeError):
    pass


def deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = deep_merge(dict(result[key]), value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"配置文件不存在：{path}")
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML 解析失败：{path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ConfigError(f"配置根节点必须是对象：{path}")
    return value


def _activate_model_route_profile(models: dict[str, Any]) -> dict[str, Any]:
    """Materialize the selected route profile into the runtime ``routes`` map.

    ``models.yaml`` keeps provider definitions separate from routing policy.  This
    lets an operator temporarily route every live task through the local Codex CLI
    and later restore the cloud routing policy with one setting (or an environment
    override), without hand-editing each agent route.
    """
    configured = str(models.get("active_route_profile") or "").strip()
    selected = os.getenv("AIRADAR_MODEL_ROUTE_PROFILE", "").strip() or configured
    if not selected:
        return copy.deepcopy(models)

    profiles = models.get("route_profiles")
    if not isinstance(profiles, Mapping):
        raise ConfigError("配置了 active_route_profile，但 route_profiles 不是对象")
    profile = profiles.get(selected)
    if not isinstance(profile, Mapping):
        raise ConfigError(f"模型路由档案不存在：{selected}")
    if "demo" in profile:
        raise ConfigError("模型路由档案不得覆盖受保护的 demo 路由")

    base_routes = models.get("routes", {})
    if not isinstance(base_routes, Mapping):
        raise ConfigError("models.yaml 的 routes 必须是对象")

    result = copy.deepcopy(models)
    result["active_route_profile"] = selected
    result["routes"] = deep_merge(dict(base_routes), profile)
    return result


class AppConfig:
    def __init__(self, data: dict[str, Any], models: dict[str, Any], agents: dict[str, Any],
                 sources: dict[str, Any], chains: dict[str, Any]) -> None:
        self.data = data
        self.models = models
        self.agents = agents
        self.sources = sources
        self.chains = chains

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, Mapping) or part not in node:
                return default
            node = node[part]
        return node

    def path(self, dotted: str, default: str) -> Path:
        return project_path(str(self.get(dotted, default)))

    @property
    def demo_mode(self) -> bool:
        return bool(self.get("app.demo_mode", True))

    @property
    def database_path(self) -> Path:
        return self.path("app.database_path", "data/industry_radar.db")

    @property
    def export_dir(self) -> Path:
        return self.path("app.export_dir", "exports")

    def route(self, route_name: str) -> dict[str, Any]:
        routes = self.models.get("routes", {})
        route = routes.get(route_name)
        if not isinstance(route, dict):
            raise ConfigError(f"模型路由不存在：{route_name}")
        return copy.deepcopy(route)

    def provider(self, provider_name: str) -> dict[str, Any]:
        provider = self.models.get("providers", {}).get(provider_name)
        if not isinstance(provider, dict):
            raise ConfigError(f"模型供应商不存在：{provider_name}")
        return copy.deepcopy(provider)

    def enabled_source_names(self) -> list[str]:
        return [
            name for name, item in self.sources.get("sources", {}).items()
            if isinstance(item, dict) and item.get("enabled", False)
        ]


def load_config(override_path: str | Path | None = None) -> AppConfig:
    load_env_file(PROJECT_ROOT / ".env.local")
    default_data = _load_yaml(CONFIG_DIR / "default.yaml")
    if override_path:
        default_data = deep_merge(default_data, _load_yaml(Path(override_path)))
    env_demo = os.getenv("AIRADAR_DEMO_MODE")
    if env_demo is not None:
        default_data.setdefault("app", {})["demo_mode"] = env_demo.lower() in {
            "1", "true", "yes", "on"
        }
    models = _activate_model_route_profile(_load_yaml(CONFIG_DIR / "models.yaml"))
    return AppConfig(
        data=default_data,
        models=models,
        agents=_load_yaml(CONFIG_DIR / "agents.yaml"),
        sources=_load_yaml(CONFIG_DIR / "data_sources.yaml"),
        chains=_load_yaml(CONFIG_DIR / "industry_chain.yaml"),
    )
