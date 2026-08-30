#!/usr/bin/env python3
"""Run one auditable live-data research acceptance test.

The command requires non-DEMO mode, scans only configured real sources, runs a
single candidate through the routed Agent workflow, and rejects Mock output.
It never sends a broker order.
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
    parser = argparse.ArgumentParser(description="真实数据 + 本地 Codex 单候选验收")
    parser.add_argument(
        "--config",
        default=str(ROOT / "config" / "live_test.yaml"),
        help="覆盖配置；默认使用隔离的 live_test 数据库",
    )
    parser.add_argument("--since-hours", type=int, default=168)
    parser.add_argument("--candidate-id", type=int)
    parser.add_argument(
        "--skip-scan",
        action="store_true",
        help="使用 live_test 数据库中已有候选，不重新抓取",
    )
    return parser


def _print(value: dict, *, stream=None) -> None:
    print(
        json.dumps(value, ensure_ascii=False, indent=2, default=str),
        file=stream or sys.stdout,
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.since_hours < 1:
        print("--since-hours 必须大于等于 1", file=sys.stderr)
        return 2

    context = create_context(args.config, seed_demo=False)
    if context.config.demo_mode:
        print("真实验收拒绝在 DEMO 模式运行", file=sys.stderr)
        return 3
    if not bool(context.config.get("safety.paper_trading_only", True)):
        print("真实验收要求 safety.paper_trading_only=true", file=sys.stderr)
        return 3
    if bool(context.config.get("safety.broker_execution_enabled", False)):
        print("真实验收拒绝启用券商执行", file=sys.stderr)
        return 3
    route_names = sorted({item.route for item in context.pipeline.definitions})
    non_local_routes = {
        name: context.config.route(name).get("provider")
        for name in route_names
        if context.config.route(name).get("provider") != "local_codex"
    }
    if non_local_routes:
        _print({
            "stage": "preflight",
            "error": "真实验收要求所有 Agent 路由在调用前均为本地 Codex",
            "non_local_routes": non_local_routes,
        }, stream=sys.stderr)
        return 3
    local_status = next(
        (
            row for row in context.llm.status_rows()
            if row.get("provider") == "local_codex"
        ),
        None,
    )
    if not local_status or not bool(local_status.get("ready", False)):
        _print({
            "stage": "preflight",
            "error": "本地 Codex CLI 尚未就绪",
        }, stream=sys.stderr)
        return 3

    scan: dict[str, object] | None = None
    if not args.skip_scan:
        scan = context.signals.ingest_enabled_sources(since_hours=args.since_hours)
        fetched = sum(int(value) for value in scan.get("source_counts", {}).values())
        if int(scan.get("enabled_sources", 0)) == 0:
            _print({"stage": "scan", "error": "没有启用真实网络数据源", "scan": scan}, stream=sys.stderr)
            return 4
        if scan.get("errors"):
            _print({"stage": "scan", "error": "真实数据源调用失败", "scan": scan}, stream=sys.stderr)
            return 4
        if fetched == 0:
            _print({"stage": "scan", "error": "数据源已启用但没有返回真实记录", "scan": scan}, stream=sys.stderr)
            return 4

    candidate_id = args.candidate_id
    if candidate_id is None:
        rows = context.db.list_candidates(limit=100)
        if scan is not None:
            batch_ids = {
                int(value) for value in scan.get("batch_candidate_ids", [])
            }
            rows = [row for row in rows if int(row["id"]) in batch_ids]
        if not rows:
            _print({
                "stage": "candidate",
                "error": "本批真实数据没有生成可研究候选",
                "scan": scan,
            }, stream=sys.stderr)
            return 5
        candidate_id = int(rows[0]["id"])

    try:
        report = context.pipeline.run(candidate_id=candidate_id)
    except Exception as exc:
        latest = context.db.latest_pipeline_run()
        _print({
            "stage": "pipeline",
            "error": str(exc),
            "pipeline_run": latest,
            "scan": scan,
        }, stream=sys.stderr)
        return 6

    runs = context.db.list_agent_runs(report.pipeline_run_id)
    failed = [row for row in runs if row["status"] == "失败"]
    successful = [row for row in runs if row["status"] == "完成"]
    providers = sorted({str(row["provider"]) for row in successful})
    models = sorted({str(row["model"]) for row in successful})
    if failed or len(runs) != 24:
        _print({
            "stage": "verification",
            "error": "Agent 运行不完整",
            "agent_count": len(runs),
            "failed_agents": [row["agent_id"] for row in failed],
        }, stream=sys.stderr)
        return 7
    if providers != ["local_codex"]:
        _print({
            "stage": "verification",
            "error": "真实验收检测到非本地 Codex Provider",
            "providers": providers,
        }, stream=sys.stderr)
        return 7
    if bool(report.content.get("demo_mode", True)):
        _print({"stage": "verification", "error": "报告被标记为 DEMO"}, stream=sys.stderr)
        return 7

    markdown_path, json_path = context.exporter.export_report(report)
    _print({
        "status": "passed",
        "paper_trading_only": True,
        "broker_order_sent": False,
        "scan": scan,
        "candidate_id": candidate_id,
        "symbol": report.symbol,
        "pipeline_run_id": report.pipeline_run_id,
        "decision": str(report.decision),
        "agent_count": len(runs),
        "completed_agents": len(successful),
        "skipped_agents": sum(row["status"] == "跳过" for row in runs),
        "providers": providers,
        "models": models,
        "markdown": str(markdown_path),
        "json": str(json_path),
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
