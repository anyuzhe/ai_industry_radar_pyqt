from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.core.database import Database
from app.domain.models import Candidate, Evidence, ResearchReport, Signal, SourceKind


def test_signal_and_candidate_round_trip(tmp_path: Path) -> None:
    db = Database(tmp_path / "roundtrip.db")
    db.initialize()
    signal_id = db.insert_signal(Signal(
        title="演示信号",
        theme="演示主题",
        symbol="D900",
        company="演示公司",
        evidence=[Evidence(
            source_name="交易所",
            source_kind=SourceKind.ANNOUNCEMENT,
            title="演示公告",
            published_at=datetime(2026, 8, 30, 8),
            official=True,
            independent_group="official",
        )],
    ))
    loaded = db.get_signal(signal_id)
    assert loaded is not None
    assert loaded.title == "演示信号"
    assert loaded.evidence[0].official is True

    candidate_id = db.upsert_candidate(Candidate(
        signal_id=signal_id,
        symbol="D900",
        company="演示公司",
        industry="演示行业",
        thesis="演示假设",
        confirmation_date=date.today() + timedelta(days=30),
        confirmation_type="演示确认",
        price_percentile_120d=25,
        theme_heat=30,
        financial_inflection_score=75,
        industry_chain_score=80,
        evidence_quality_score=85,
        crowding_score=20,
    ))
    loaded_candidate = db.get_candidate(candidate_id)
    assert loaded_candidate is not None
    assert loaded_candidate.symbol == "D900"
    assert db.table_count("signals") == 1
    assert db.table_count("candidates") == 1


def test_initialize_migrates_legacy_position_schema(tmp_path: Path) -> None:
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book TEXT NOT NULL,
                symbol TEXT NOT NULL,
                company TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                entry_price REAL NOT NULL,
                current_price REAL NOT NULL,
                stop_price REAL,
                opened_at TEXT NOT NULL,
                closed_at TEXT,
                thesis TEXT NOT NULL DEFAULT '',
                source_decision_id INTEGER
            )
            """
        )

    db = Database(path)
    db.initialize()

    with sqlite3.connect(path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(positions)")}
        version = conn.execute(
            "SELECT value FROM schema_meta WHERE key='version'"
        ).fetchone()[0]
    assert {
        "source_candidate_id", "theme", "weight_key", "benchmark_symbol",
        "entry_benchmark_price",
    }.issubset(columns)
    assert version == "2"
    for table in (
        "position_snapshots", "performance_reviews", "learning_weight_versions",
        "scheduled_scan_runs",
    ):
        assert db.table_count(table) == 0


def test_report_and_pipeline_completion_are_atomic(tmp_path: Path) -> None:
    db = Database(tmp_path / "atomic-report.db")
    db.initialize()
    report = ResearchReport(
        pipeline_run_id="RUN-MISSING",
        symbol="000001.SZ",
        title="原子事务测试",
        thesis="不存在对应运行时不得留下报告",
        evidence_summary="测试证据",
    )

    with pytest.raises(ValueError, match="流水线运行不存在"):
        db.save_report_and_complete_run(report, total_cost_cny=0.0)

    assert db.table_count("reports") == 0


def test_report_and_pipeline_completion_commit_together(tmp_path: Path) -> None:
    db = Database(tmp_path / "completed-report.db")
    db.initialize()
    db.create_pipeline_run("RUN-COMPLETE", None, None)
    report = ResearchReport(
        pipeline_run_id="RUN-COMPLETE",
        symbol="000001.SZ",
        title="完成事务测试",
        thesis="报告和完成状态应同时提交",
        evidence_summary="测试证据",
    )

    report_id = db.save_report_and_complete_run(report, total_cost_cny=1.25)

    run = db.fetch_one("SELECT * FROM pipeline_runs WHERE id=?", ("RUN-COMPLETE",))
    assert report_id > 0
    assert db.table_count("reports") == 1
    assert run is not None
    assert run["status"] == "完成"
    assert run["decision"] == "观望"
    assert run["total_cost_cny"] == pytest.approx(1.25)
    assert run["ended_at"]
