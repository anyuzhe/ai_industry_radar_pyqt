from __future__ import annotations

import json
import sqlite3

import pytest

from app.domain.models import DecisionLabel, LLMResponse


def test_full_demo_pipeline_runs_24_agents(app_context) -> None:
    candidate = app_context.db.list_candidates(limit=1)[0]
    report = app_context.pipeline.run(candidate_id=int(candidate["id"]))
    runs = app_context.db.list_agent_runs(report.pipeline_run_id)
    assert len(runs) == 24
    assert all(row["status"] in {"完成", "跳过"} for row in runs)
    assert report.decision in {DecisionLabel.BUY_CANDIDATE, DecisionLabel.WATCH, DecisionLabel.REJECT}
    assert report.content["execution"]["paper_trading_only"] is True
    assert report.content["execution"]["live_order_sent"] is False
    assert app_context.db.table_count("reports") == 1


def test_rejected_ambush_candidate_skips_expensive_research(app_context) -> None:
    row = next(item for item in app_context.db.list_candidates() if item["symbol"] == "D003")
    assert row["status"] == "不入池"
    report = app_context.pipeline.run(candidate_id=int(row["id"]))
    runs = {item["agent_id"]: item for item in app_context.db.list_agent_runs(report.pipeline_run_id)}
    assert len(runs) == 24
    assert runs["industry_analyst"]["status"] == "跳过"
    assert runs["decision_manager"]["status"] == "跳过"
    assert runs["daily_auditor"]["status"] == "完成"
    assert report.decision != DecisionLabel.BUY_CANDIDATE


def test_pipeline_rejects_overlapping_runs(app_context) -> None:
    candidate = app_context.db.list_candidates(limit=1)[0]
    assert app_context.pipeline._execution_lock.acquire(blocking=False)
    try:
        with pytest.raises(RuntimeError, match="深研流水线在运行"):
            app_context.pipeline.run(candidate_id=int(candidate["id"]))
    finally:
        app_context.pipeline._execution_lock.release()


def test_pipeline_fails_instead_of_saving_report_when_required_agent_fails(
    app_context, monkeypatch
) -> None:
    candidate = app_context.db.list_candidates(limit=1)[0]

    def fail_generate(*_args, **_kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(app_context.llm, "generate", fail_generate)

    with pytest.raises(RuntimeError, match="必要 Agent 执行失败"):
        app_context.pipeline.run(candidate_id=int(candidate["id"]))

    latest = app_context.db.latest_pipeline_run()
    assert latest is not None
    assert latest["status"] == "失败"
    assert app_context.db.table_count("reports") == 0
    runs = app_context.db.list_agent_runs(str(latest["id"]))
    assert runs[0]["status"] == "失败"


def test_pipeline_rolls_back_report_when_completion_update_fails(app_context) -> None:
    candidate = app_context.db.list_candidates(limit=1)[0]
    app_context.db.execute(
        """
        CREATE TRIGGER reject_completed_pipeline
        BEFORE UPDATE OF status ON pipeline_runs
        WHEN NEW.status='完成'
        BEGIN
            SELECT RAISE(ABORT, 'forced completion failure');
        END
        """
    )

    with pytest.raises(sqlite3.IntegrityError, match="forced completion failure"):
        app_context.pipeline.run(candidate_id=int(candidate["id"]))

    latest = app_context.db.latest_pipeline_run()
    assert latest is not None
    assert latest["status"] == "失败"
    assert app_context.db.table_count("reports") == 0
    assert len(app_context.db.list_agent_runs(str(latest["id"]))) == 24


def test_missing_director_admission_fails_closed_before_deep_research(
    app_context, monkeypatch
) -> None:
    candidate = app_context.db.list_candidates(limit=1)[0]
    app_context.db.execute(
        "UPDATE candidates SET status='产业埋伏池·观察' WHERE id=?",
        (int(candidate["id"]),),
    )

    def generate(*_args, **_kwargs):
        data = {
            "summary": "结构化输出但没有深研批准字段",
            "facts": [],
            "unknowns": ["admitted 缺失"],
            "confidence": 20,
        }
        return LLMResponse(
            text=json.dumps(data, ensure_ascii=False),
            json_data=data,
            provider="test-provider",
            model="test-model",
        )

    monkeypatch.setattr(app_context.llm, "generate", generate)

    with pytest.raises(RuntimeError, match="情报总监"):
        app_context.pipeline.run(candidate_id=int(candidate["id"]))

    latest = app_context.db.latest_pipeline_run()
    assert latest is not None
    runs = {
        row["agent_id"]: row
        for row in app_context.db.list_agent_runs(str(latest["id"]))
    }
    assert runs["intelligence_director"]["status"] == "失败"
    assert "industry_analyst" not in runs
    assert app_context.db.table_count("reports") == 0
