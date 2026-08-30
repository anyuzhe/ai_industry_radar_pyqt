from __future__ import annotations

from pathlib import Path

import yaml

from app.agents.definitions import load_agent_definitions
from app.core.config import load_config
from app.core.paths import PROJECT_ROOT


def _env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    path = Path(PROJECT_ROOT) / ".env.example"
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _models_config() -> dict:
    path = Path(PROJECT_ROOT) / "config" / "models.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_exactly_24_ordered_agents() -> None:
    config = load_config()
    agents = load_agent_definitions(config)
    assert len(agents) == 24
    assert [agent.order for agent in agents] == list(range(1, 25))
    assert len({agent.id for agent in agents}) == 24
    assert agents[0].id == "trend_radar"
    assert agents[-1].id == "cfo"


def test_safety_defaults_block_live_execution() -> None:
    config = load_config()
    assert config.get("safety.paper_trading_only") is True
    assert config.get("safety.broker_execution_enabled") is False
    assert config.get("safety.require_human_approval") is True
    assert "place_live_order" in config.get("safety.prohibited_actions")


def test_deepseek_and_kimi_openai_compatible_configuration() -> None:
    models = _models_config()
    env_example = _env_example()
    expected = {
        "deepseek": {
            "api_key_env": "DEEPSEEK_API_KEY",
            "base_url_env": "DEEPSEEK_BASE_URL",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-v4-pro",
        },
        "kimi": {
            "api_key_env": "MOONSHOT_API_KEY",
            "base_url_env": "MOONSHOT_BASE_URL",
            "base_url": "https://api.moonshot.cn/v1",
            "model": "kimi-k3",
        },
    }

    for provider_name, item in expected.items():
        provider = models["providers"][provider_name]
        assert provider["type"] == "openai_compatible"
        assert provider["enabled"] is True
        assert provider["api_key_env"] == item["api_key_env"]
        assert provider["base_url_env"] == item["base_url_env"]
        assert item["model"] in provider["models"]
        assert env_example[item["api_key_env"]] == ""
        assert env_example[item["base_url_env"]] == item["base_url"]

    providers = models["providers"]
    assert providers["deepseek"]["models"]["deepseek-v4-pro"]["context_window"] == 1_000_000
    assert providers["kimi"]["models"]["kimi-k3"]["context_window"] == 1_000_000


def test_active_profile_routes_every_live_task_to_local_codex(monkeypatch) -> None:
    monkeypatch.delenv("AIRADAR_MODEL_ROUTE_PROFILE", raising=False)
    models = load_config().models
    routes = models["routes"]

    assert models["active_route_profile"] == "local_codex"
    assert routes["demo"] == {
        "provider": "mock",
        "model": "deterministic-demo",
    }
    for route_name, route in routes.items():
        if route_name == "demo":
            continue
        assert route == {
            "provider": "local_codex",
            "model": "gpt-5.6-luna",
        }

    codex = models["providers"]["local_codex"]
    assert codex["type"] == "codex_cli"
    assert codex["enabled"] is True
    assert codex["executable_env"] == "CODEX_CLI_PATH"
    assert "gpt-5.6-luna" in codex["models"]


def test_cloud_routes_can_be_restored_with_one_profile_override(monkeypatch) -> None:
    monkeypatch.setenv("AIRADAR_MODEL_ROUTE_PROFILE", "cloud_api")
    models = load_config().models
    routes = models["routes"]

    assert models["active_route_profile"] == "cloud_api"
    assert routes["demo"]["provider"] == "mock"
    assert routes["cheap"] == {
        "provider": "deepseek",
        "model": "deepseek-v4-pro",
        "fallback": "kimi",
    }
    assert routes["kimi"] == {
        "provider": "kimi",
        "model": "kimi-k3",
        "fallback": "local",
    }
    assert routes["decision"] == {
        "provider": "local_codex",
        "model": "gpt-5.6-luna",
        "fallback": "kimi",
    }
