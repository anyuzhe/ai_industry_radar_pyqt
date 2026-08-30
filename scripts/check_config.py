#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agents.definitions import load_agent_definitions  # noqa: E402
from app.core.config import ConfigError, load_config  # noqa: E402
from app.llm.registry import LLMRegistry  # noqa: E402


def main() -> int:
    try:
        config = load_config()
        definitions = load_agent_definitions(config)
        assert len(definitions) == 24, f"Agent 数量应为 24，实际为 {len(definitions)}"
        assert [item.order for item in definitions] == list(range(1, 25)), "Agent 顺序不连续"
        registry = LLMRegistry(config)
        for route in config.models.get("routes", {}):
            resolved = registry.resolve(route, force_demo=(route == "demo"))
            print(f"[OK] route={route:<10} -> {resolved.provider_name}/{resolved.model}")
        print(f"[OK] database={config.database_path}")
        print(f"[OK] safety.paper_trading_only={config.get('safety.paper_trading_only')}")
        print("配置检查通过。")
        return 0
    except (AssertionError, ConfigError, Exception) as exc:
        print(f"配置检查失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
