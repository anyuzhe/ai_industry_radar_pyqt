#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.bootstrap import create_context  # noqa: E402


def main() -> int:
    context = create_context(seed_demo=True)
    candidates = context.db.list_candidates(limit=1)
    if not candidates:
        print("没有演示候选", file=sys.stderr)
        return 1
    report = context.pipeline.run(candidate_id=int(candidates[0]["id"]))
    row = context.db.list_reports(limit=1)[0]
    saved_report = context.db.get_report(int(row["id"]))
    if saved_report is None:
        print("报告落库失败", file=sys.stderr)
        return 1
    md_path, json_path = context.exporter.export_report(saved_report)
    print(f"run={report.pipeline_run_id}")
    print(f"decision={report.decision}")
    print(f"agents={len(context.db.list_agent_runs(report.pipeline_run_id))}")
    print(f"markdown={md_path}")
    print(f"json={json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
