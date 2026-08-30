#!/usr/bin/env python3
"""Fetch all enabled news/market sources and persist newly discovered signals.

This command is deliberately research-only: it never invokes broker execution.
It is suitable for cron/Task Scheduler after the operator has configured and
licensed each external source.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.bootstrap import create_context  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="扫描已启用的数据源并更新候选池")
    parser.add_argument(
        "--since-hours",
        type=int,
        default=48,
        help="仅请求最近多少小时的数据；默认 48",
    )
    parser.add_argument("--config", help="可选：覆盖 default.yaml 的配置文件")
    parser.add_argument(
        "--fail-on-source-error",
        action="store_true",
        help="任一数据源失败时返回非零退出码，便于定时任务报警",
    )
    parser.add_argument(
        "--fail-if-empty",
        action="store_true",
        help="没有启用任何网络数据源时返回非零退出码",
    )
    parser.add_argument(
        "--fail-if-no-records",
        action="store_true",
        help="数据源已启用但本轮没有返回任何真实记录时也返回非零退出码",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.since_hours < 1:
        print("--since-hours 必须大于等于 1", file=sys.stderr)
        return 2

    context = create_context(args.config, seed_demo=False)
    result = context.signals.ingest_enabled_sources(since_hours=args.since_hours)
    result["paper_trading_only"] = bool(
        context.config.get("safety.paper_trading_only", True)
    )
    result["broker_execution_enabled"] = bool(
        context.config.get("safety.broker_execution_enabled", False)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))

    if args.fail_if_empty and int(result["enabled_sources"]) == 0:
        return 3
    if args.fail_on_source_error and result["errors"]:
        return 4
    if args.fail_if_no_records and sum(
        int(value) for value in result.get("source_counts", {}).values()
    ) == 0:
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
