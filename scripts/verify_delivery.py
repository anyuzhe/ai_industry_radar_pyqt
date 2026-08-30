#!/usr/bin/env python3
"""Run reproducible delivery checks without requiring live API credentials."""
from __future__ import annotations

import argparse
import compileall
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Iterable

import yaml

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = (
    "README.md",
    "run.py",
    "config/default.yaml",
    "config/models.yaml",
    "config/agents.yaml",
    "docs/transcripts/01_视频一_精校逐字稿.md",
    "docs/transcripts/02_视频二_精校逐字稿.md",
    "docs/transcripts/00_校勘说明与高置信度错词表.md",
    "app/orchestration/pipeline.py",
    "app/ui/main_window.py",
)

SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{24,}\b"),
)


def source_files() -> Iterable[Path]:
    for base in ("app", "config", "docs", "scripts", "tests"):
        for path in (ROOT / base).rglob("*"):
            if path.is_file() and path.suffix.lower() in {
                ".py", ".yaml", ".yml", ".md", ".txt", ".json", ".csv"
            }:
                yield path
    for name in ("README.md", ".env.example"):
        path = ROOT / name
        if path.exists():
            yield path


def verify_structure() -> list[str]:
    errors: list[str] = []
    for relative in REQUIRED_FILES:
        if not (ROOT / relative).is_file():
            errors.append(f"缺少文件：{relative}")

    agents_doc = yaml.safe_load((ROOT / "config/agents.yaml").read_text(encoding="utf-8"))
    agents = agents_doc.get("agents", [])
    orders = [int(item.get("order", -1)) for item in agents]
    agent_ids = [str(item.get("id", "")) for item in agents]
    if len(agents) != 24:
        errors.append(f"Agent 数量应为 24，实际为 {len(agents)}")
    if orders != list(range(1, 25)):
        errors.append("Agent order 必须为连续的 1–24")
    if len(agent_ids) != len(set(agent_ids)):
        errors.append("Agent id 存在重复")

    defaults = yaml.safe_load((ROOT / "config/default.yaml").read_text(encoding="utf-8"))
    safety = defaults.get("safety", {})
    if safety.get("paper_trading_only") is not True:
        errors.append("paper_trading_only 必须保持 true")
    if safety.get("broker_execution_enabled") is not False:
        errors.append("broker_execution_enabled 必须保持 false")
    if safety.get("require_human_approval") is not True:
        errors.append("require_human_approval 必须保持 true")
    if defaults.get("pipeline", {}).get("save_chain_of_thought") is not False:
        errors.append("save_chain_of_thought 必须保持 false")

    models = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    required_routes = {
        "demo", "cheap", "audit", "research", "vision", "contrarian", "decision", "local"
    }
    actual_routes = set((models.get("routes") or {}).keys())
    active_profile = str(models.get("active_route_profile") or "")
    profile_routes = (models.get("route_profiles") or {}).get(active_profile, {})
    if isinstance(profile_routes, dict):
        actual_routes.update(profile_routes)
    if not required_routes.issubset(actual_routes):
        errors.append(f"模型路由缺失：{sorted(required_routes - actual_routes)}")

    page_files = list((ROOT / "app/ui/pages").glob("*.py"))
    actual_pages = {path.stem for path in page_files if path.stem != "__init__"}
    expected_pages = {
        "dashboard", "signals", "pipeline", "ambush", "industry_chain", "reports",
        "backtest", "portfolio", "calendar", "learning", "health", "settings",
    }
    if actual_pages != expected_pages:
        errors.append(
            f"UI 页面集合不匹配；缺少={sorted(expected_pages-actual_pages)}，"
            f"多出={sorted(actual_pages-expected_pages)}"
        )

    local_env = ROOT / ".env.local"
    if local_env.exists() and os.name != "nt":
        mode = stat.S_IMODE(local_env.stat().st_mode)
        if mode & 0o077:
            errors.append(".env.local 权限过宽；请执行 chmod 600 .env.local")
    return errors


def verify_no_secrets() -> list[str]:
    hits: list[str] = []
    for path in source_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                hits.append(str(path.relative_to(ROOT)))
                break
    return hits


def run_command(args: list[str]) -> int:
    print("$", " ".join(args))
    result = subprocess.run(args, cwd=ROOT, check=False)
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="验证交付包结构、配置、测试与密钥卫生")
    parser.add_argument("--skip-tests", action="store_true", help="跳过 pytest")
    args = parser.parse_args(argv)

    errors = verify_structure()
    secret_hits = verify_no_secrets()
    if secret_hits:
        errors.append("疑似真实密钥出现在：" + ", ".join(secret_hits))

    print("[CHECK] Python 语法编译")
    if not compileall.compile_dir(ROOT, quiet=1, force=True):
        errors.append("compileall 失败")

    if run_command([sys.executable, "scripts/check_config.py"]) != 0:
        errors.append("配置检查失败")
    if not args.skip_tests and run_command([sys.executable, "-m", "pytest", "-ra"]) != 0:
        errors.append("pytest 失败")

    if errors:
        print("\n[FAILED]")
        for error in errors:
            print(f"- {error}")
        return 1

    print("\n[OK] 交付结构、安全配置、语法、模型路由与自动化测试均通过。")
    print("[NOTE] 无 PyQt6 的构建机上，窗口级冒烟测试会按设计跳过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
