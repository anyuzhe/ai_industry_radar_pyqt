from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.data.base import DataSourceError
from app.domain.models import DecisionLabel, Evidence, Signal, SourceKind


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_VERSION_CHECK = (
    "sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13))"
)


def test_non_demo_pipeline_never_falls_back_to_mock(app_context, monkeypatch) -> None:
    app_context.config.data["app"]["demo_mode"] = False
    configured = app_context.config.sources["sources"]
    configured["mock"]["enabled"] = True
    configured["tushare"]["enabled"] = False
    configured["akshare"]["enabled"] = False

    def unexpected_mock_call(*_args, **_kwargs):
        pytest.fail("非 DEMO 流程调用了 Mock 行情")

    monkeypatch.setattr(
        app_context.data_sources.get("mock"), "price_history", unexpected_mock_call
    )
    candidate = app_context.db.list_candidates(limit=1)[0]

    with pytest.raises(DataSourceError, match="不会回退到 Mock 行情"):
        app_context.pipeline.run(candidate_id=int(candidate["id"]))

    run = app_context.db.latest_pipeline_run()
    assert run is not None
    assert run["status"] == "失败"
    assert "启用 tushare 或 akshare" in run["error"]
    assert app_context.db.table_count("reports") == 0


def test_non_demo_market_source_uses_enabled_real_adapter(app_context) -> None:
    app_context.config.data["app"]["demo_mode"] = False
    configured = app_context.config.sources["sources"]
    configured["mock"]["enabled"] = True
    configured["akshare"]["enabled"] = True
    expected = app_context.data_sources.get("akshare")

    assert app_context.pipeline._market_source() is expected


def test_non_demo_cannot_reset_real_signals_with_demo_data(app_context) -> None:
    before = app_context.db.table_count("signals")
    app_context.config.data["app"]["demo_mode"] = False

    with pytest.raises(DataSourceError, match="禁止写入或重置演示信号"):
        app_context.signals.ingest_demo(reset=True)

    assert app_context.db.table_count("signals") == before


def test_non_demo_registry_never_lists_mock_as_enabled(app_context) -> None:
    app_context.config.data["app"]["demo_mode"] = False
    app_context.config.sources["sources"]["mock"]["enabled"] = True

    assert "mock" not in {source.name for source in app_context.data_sources.enabled()}
    mock_health = next(
        row for row in app_context.data_sources.health_rows()
        if row["source_name"] == "mock"
    )
    assert mock_health["enabled"] is False
    assert mock_health["status"] == "非 DEMO 安全禁用"


def test_rescreen_ages_real_evidence_and_keeps_confirmation_date_anchored(
    app_context,
) -> None:
    published = datetime.now() - timedelta(days=10)
    signal_id = app_context.db.insert_signal(Signal(
        title="旧算力项目公告",
        theme="算力",
        symbol="600186",
        company="样例公司",
        captured_at=published,
        evidence=[Evidence(
            source_name="测试聚合源",
            source_kind=SourceKind.ANNOUNCEMENT,
            title="旧算力项目公告",
            published_at=published,
            quality_score=0.8,
        )],
    ))

    app_context.signals.screen_all()

    stored_signal = app_context.db.get_signal(signal_id)
    candidate_row = app_context.db.fetch_one(
        "SELECT id FROM candidates WHERE signal_id=?", (signal_id,)
    )
    assert stored_signal is not None
    assert stored_signal.theme_age_days >= 10
    assert candidate_row is not None
    candidate = app_context.db.get_candidate(int(candidate_row["id"]))
    assert candidate is not None
    assert candidate.confirmation_date == published.date() + timedelta(days=30)


def test_stale_evidence_blocks_buy_candidate_decision(app_context) -> None:
    published = datetime.now() - timedelta(days=10)
    signal_id = app_context.db.insert_signal(Signal(
        title="过期机器人项目公告",
        theme="机器人",
        symbol="300001",
        company="样例公司",
        captured_at=published,
        evidence=[Evidence(
            source_name="测试聚合源",
            source_kind=SourceKind.ANNOUNCEMENT,
            title="过期机器人项目公告",
            published_at=published,
            quality_score=0.8,
        )],
    ))
    app_context.signals.screen_all()
    signal = app_context.db.get_signal(signal_id)
    candidate_row = app_context.db.fetch_one(
        "SELECT id FROM candidates WHERE signal_id=?", (signal_id,)
    )
    assert signal is not None and candidate_row is not None
    candidate = app_context.db.get_candidate(int(candidate_row["id"]))
    assert candidate is not None
    app_context.pipeline._run_id = "STALE-EVIDENCE-TEST"

    report = app_context.pipeline._assemble_report(
        signal,
        candidate,
        {"decision_manager": {"decision": str(DecisionLabel.BUY_CANDIDATE)}},
    )

    assert report.decision is DecisionLabel.WATCH
    assert "最新证据已超过有效期" in report.content["safety_reasons"]


@pytest.mark.parametrize(
    ("relative_path", "rebuild_marker"),
    [
        ("scripts/setup_macos_m1.command", "rm -rf -- .venv"),
        ("scripts/setup_windows.bat", 'rmdir /s /q ".venv"'),
    ],
)
def test_setup_scripts_validate_supported_python_and_rebuild_bad_venv(
    relative_path: str, rebuild_marker: str
) -> None:
    script = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")

    # Both the selected interpreter and an existing venv are checked against
    # the same explicit 3.10--3.13 allow-list before dependencies are installed.
    assert script.count(SUPPORTED_VERSION_CHECK) >= 2
    assert rebuild_marker in script
    assert "3.10" in script
    assert "3.13" in script
