#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.bootstrap import create_context  # noqa: E402


def main() -> int:
    context = create_context(seed_demo=False)
    if not context.config.demo_mode:
        print("拒绝重置：当前为非 DEMO 模式，不会删除真实数据。", file=sys.stderr)
        return 2
    with context.db.transaction() as conn:
        for table in (
            "performance_reviews", "position_snapshots", "agent_runs", "reports",
            "pipeline_runs", "confirmations", "candidates", "evidence", "signals",
            "positions", "learning_weight_versions", "learning_events",
            "scheduled_scan_runs", "budget_ledger", "backtest_runs", "source_health",
        ):
            conn.execute(f"DELETE FROM {table}")
    context.signals.ingest_demo(reset=False)
    context.portfolio.seed_demo()
    context.learning.seed_demo()
    context.health.refresh_sources()
    print("演示数据已重置。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
