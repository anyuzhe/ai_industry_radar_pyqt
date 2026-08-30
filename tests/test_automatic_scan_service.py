from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.orchestration.automatic_scheduler import TickStatus
from app.services.automatic_scan_service import AutomaticScanService
from app.services.learning_service import LearningService
from app.services.performance_service import PerformanceLearningService
from app.services.portfolio_service import PortfolioService


SHANGHAI = ZoneInfo("Asia/Shanghai")


def next_session(day: date | None = None) -> datetime:
    target = day or date.today()
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return datetime(target.year, target.month, target.day, 8, 35, tzinfo=SHANGHAI)


@dataclass
class ReportStub:
    candidate_id: int
    created_at: datetime

    @property
    def pipeline_run_id(self) -> str:
        return f"RUN-{self.candidate_id}"

    @property
    def id(self):
        return None

    @property
    def symbol(self) -> str:
        return f"S{self.candidate_id}"

    @property
    def decision(self) -> str:
        return "观望"

    @property
    def confidence(self) -> float:
        return 61.5


class PipelineSpy:
    def __init__(self, now: datetime, fail_on: set[int] | None = None) -> None:
        self.now = now
        self.fail_on = fail_on or set()
        self.candidate_ids: list[int] = []

    def run(self, *, candidate_id: int):
        self.candidate_ids.append(candidate_id)
        if candidate_id in self.fail_on:
            raise RuntimeError(f"pipeline failed for {candidate_id}")
        return ReportStub(candidate_id, self.now)


class PortfolioStub:
    def __init__(self, result: dict | None = None) -> None:
        self.result = result or {"created": 0, "skipped": 0, "errors": {}}
        self.candidate_ids: list[list[int]] = []

    def sync_shadow_candidates(self, candidate_ids: list[int]):
        self.candidate_ids.append(candidate_ids)
        return self.result


class PerformanceStub:
    def __init__(self, result: dict | None = None) -> None:
        self.result = result or {
            "positions": 0,
            "captured": 0,
            "reviews_created": 0,
            "weight_proposal": None,
            "errors": {},
        }
        self.observed_at: list[datetime] = []

    def capture(self, now: datetime):
        self.observed_at.append(now)
        return self.result


def test_demo_run_rescreens_without_network_and_persists_full_result(
    app_context, monkeypatch
) -> None:
    now = next_session()
    app_context.config.data["ambush_pool"]["theme_heat_max"] = 100
    pipeline = PipelineSpy(now)
    portfolio = PortfolioService(
        app_context.config, app_context.db, app_context.data_sources
    )
    learning = LearningService(app_context.db, app_context.config)
    performance = PerformanceLearningService(
        app_context.config,
        app_context.db,
        app_context.data_sources,
        learning,
    )
    real_screen = app_context.signals.screen_all
    rescans: list[bool] = []

    def rescreen():
        rescans.append(True)
        return real_screen()

    monkeypatch.setattr(app_context.signals, "screen_all", rescreen)
    monkeypatch.setattr(
        app_context.signals,
        "ingest_enabled_sources",
        lambda **_kwargs: pytest.fail("DEMO 自动调度不得联网抓取数据源"),
    )
    service = AutomaticScanService(
        app_context.config,
        app_context.db,
        app_context.signals,
        pipeline,
        portfolio,
        performance,
        clock=lambda: now,
        grace_period=timedelta(minutes=20),
        max_candidates=10,
    )

    result = service.run_due()

    assert result.status is TickStatus.SUCCEEDED
    assert rescans == [True]
    candidates = app_context.db.list_candidates()
    assert pipeline.candidate_ids == [
        int(row["id"])
        for row in candidates
        if str(row["status"]).startswith("产业埋伏池")
    ]
    stored = app_context.db.list_scheduled_scans(limit=1)[0]
    assert stored["status"] == "完成"
    assert stored["ended_at"] == now.isoformat()
    assert stored["result"]["scan"]["metadata"]["mode"] == "demo_rescreen"
    assert stored["result"]["scan"]["metadata"]["network_fetch"] is False
    assert stored["result"]["scan"]["metadata"]["performance"]["captured"] >= 1
    json.dumps(stored["result"], ensure_ascii=False)


def test_non_demo_uses_live_ingest_then_shadow_performance_and_pipeline(
    app_context, monkeypatch
) -> None:
    now = next_session()
    app_context.config.data["app"]["demo_mode"] = False
    for row in app_context.db.list_candidates()[:2]:
        app_context.db.execute(
            "UPDATE candidates SET status='产业埋伏池·观察' WHERE id=?",
            (int(row["id"]),),
        )
    ingest_calls: list[int] = []

    def live_ingest(*, since_hours: int):
        ingest_calls.append(since_hours)
        return {
            "enabled_sources": 2,
            "inserted": 3,
            "skipped_duplicates": 1,
            "candidate_count": 4,
            "source_counts": {"rss": 2, "news": 1},
            "errors": {},
        }

    monkeypatch.setattr(app_context.signals, "ingest_enabled_sources", live_ingest)
    monkeypatch.setattr(
        app_context.signals,
        "screen_all",
        lambda: pytest.fail("生产模式应由 ingest_enabled_sources 负责采集与筛选"),
    )
    portfolio = PortfolioStub()
    performance = PerformanceStub()
    pipeline = PipelineSpy(now)
    service = AutomaticScanService(
        app_context.config,
        app_context.db,
        app_context.signals,
        pipeline,
        portfolio,
        performance,
        clock=lambda: now,
        grace_period=timedelta(minutes=20),
        since_hours=36,
        max_candidates=10,
    )

    result = service.run_due()

    candidates = app_context.db.list_candidates()
    all_candidate_ids = [int(row["id"]) for row in candidates]
    research_candidate_ids = [
        int(row["id"])
        for row in candidates
        if str(row["status"]).startswith("产业埋伏池")
    ]
    assert result.status is TickStatus.SUCCEEDED
    assert ingest_calls == [36]
    assert portfolio.candidate_ids == [all_candidate_ids]
    assert performance.observed_at == [now]
    assert pipeline.candidate_ids == research_candidate_ids
    metadata = result.slots[0].scan.metadata
    assert metadata["mode"] == "live_ingest"
    assert metadata["network_fetch"] is True
    assert metadata["ingestion"]["inserted"] == 3


def test_component_and_pipeline_errors_are_structured_persisted_and_do_not_stop_others(
    app_context, monkeypatch
) -> None:
    now = next_session()
    app_context.config.data["app"]["demo_mode"] = False
    for row in app_context.db.list_candidates()[:2]:
        app_context.db.execute(
            "UPDATE candidates SET status='产业埋伏池·观察' WHERE id=?",
            (int(row["id"]),),
        )
    monkeypatch.setattr(
        app_context.signals,
        "ingest_enabled_sources",
        lambda **_kwargs: {
            "enabled_sources": 1,
            "inserted": 0,
            "errors": {"rss": "timeout"},
        },
    )
    pipeline = PipelineSpy(now)
    service = AutomaticScanService(
        app_context.config,
        app_context.db,
        app_context.signals,
        pipeline,
        PortfolioStub({
            "created": 0,
            "skipped": 0,
            "errors": {"BAD.SH": "price missing"},
        }),
        PerformanceStub({
            "positions": 1,
            "captured": 0,
            "reviews_created": 0,
            "weight_proposal": None,
            "errors": {"shadow:BAD.SH:1": "benchmark missing"},
        }),
        clock=lambda: now,
        grace_period=timedelta(minutes=20),
        max_candidates=10,
    )

    result = service.run_due()

    assert result.status is TickStatus.PARTIAL_FAILURE
    assert pipeline.candidate_ids == []
    codes = {error.code for error in result.errors}
    assert codes == {
        "SOURCE_INGEST_FAILED",
        "SHADOW_POSITION_FAILED",
        "POSITION_PERFORMANCE_FAILED",
    }
    stored = app_context.db.list_scheduled_scans(limit=1)[0]
    assert stored["status"] == "部分失败"
    assert "SOURCE_INGEST_FAILED" in stored["error"]
    assert stored["result"]["research"] == []
    assert (
        stored["result"]["scan"]["metadata"]["research_suppressed_reason"]
        == "至少一个真实数据源失败"
    )
    json.dumps(stored["result"], ensure_ascii=False)


def test_non_demo_zero_record_scan_does_not_research_stale_candidates(
    app_context, monkeypatch
) -> None:
    now = next_session()
    app_context.config.data["app"]["demo_mode"] = False
    app_context.db.execute(
        "UPDATE candidates SET status='产业埋伏池·观察'"
    )
    monkeypatch.setattr(
        app_context.signals,
        "ingest_enabled_sources",
        lambda **_kwargs: {
            "enabled_sources": 1,
            "inserted": 0,
            "source_counts": {"akshare": 0},
            "errors": {},
        },
    )
    pipeline = PipelineSpy(now)
    service = AutomaticScanService(
        app_context.config,
        app_context.db,
        app_context.signals,
        pipeline,
        PortfolioStub(),
        PerformanceStub(),
        clock=lambda: now,
        grace_period=timedelta(minutes=20),
        max_candidates=10,
    )

    result = service.run_due()

    assert result.status is TickStatus.SUCCEEDED
    assert pipeline.candidate_ids == []
    metadata = result.slots[0].scan.metadata
    assert metadata["available_research_candidate_count"] > 0
    assert metadata["research_candidate_count"] == 0
    assert metadata["research_suppressed_reason"] == "本轮没有返回真实记录"


def test_database_claim_prevents_duplicate_across_service_instances(
    app_context
) -> None:
    now = next_session()
    app_context.config.data["ambush_pool"]["theme_heat_max"] = 100
    pipeline = PipelineSpy(now)
    portfolio = PortfolioStub()
    performance = PerformanceStub()

    def build_service() -> AutomaticScanService:
        return AutomaticScanService(
            app_context.config,
            app_context.db,
            app_context.signals,
            pipeline,
            portfolio,
            performance,
            clock=lambda: now,
            grace_period=timedelta(minutes=20),
        )

    first = build_service().run_due()
    calls_after_first = list(pipeline.candidate_ids)
    duplicate = build_service().run_due()

    assert first.status is TickStatus.SUCCEEDED
    assert duplicate.status is TickStatus.ALREADY_RUN
    assert pipeline.candidate_ids == calls_after_first
    assert len(app_context.db.list_scheduled_scans()) == 1
