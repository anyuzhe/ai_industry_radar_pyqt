from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from app.data.base import DataSource, DataSourceError
from app.data.local_import import LocalImportDataSource
from app.data.rss_source import RSSDataSource
from app.domain.models import Evidence, Signal, SourceKind
from scripts import run_live_scan


def test_local_import_parses_false_and_nan_safely(tmp_path: Path) -> None:
    path = tmp_path / "signals.csv"
    path.write_text(
        "title,theme,source,official,quality_score,heat_score,published_at\n"
        "事件A,半导体,媒体,false,0.91,35,2026-08-30T08:00:00\n"
        "事件B,医药,交易所,是,0.95,20,2026-08-30T09:00:00\n",
        encoding="utf-8",
    )
    signals = LocalImportDataSource().import_signals(path)
    assert len(signals) == 2
    assert signals[0].evidence[0].official is False
    assert signals[0].evidence[0].source_kind == SourceKind.LOCAL
    assert signals[1].evidence[0].official is True
    assert signals[1].evidence[0].source_kind == SourceKind.OFFICIAL


def test_rss_parse_error_is_reported_instead_of_looking_empty(monkeypatch) -> None:
    class BrokenFeed:
        bozo = True
        bozo_exception = ValueError("malformed xml")
        entries: list[object] = []

    class FakeParser:
        @staticmethod
        def parse(_url: str) -> BrokenFeed:
            return BrokenFeed()

    source = RSSDataSource(feeds=["https://example.test/feed.xml"])
    monkeypatch.setattr(source, "_feedparser", lambda: FakeParser())

    with pytest.raises(DataSourceError, match="RSS 订阅 #1 解析失败"):
        source.fetch_signals()


class _FakeLiveSource(DataSource):
    name = "fake_live"

    def health_check(self) -> dict:
        return {"source_name": self.name, "status": "正常"}

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        del since
        evidence = Evidence(
            source_name="测试官方源",
            source_kind=SourceKind.OFFICIAL,
            title="产业确认事件",
            url="https://example.test/event/1",
            published_at=datetime(2026, 8, 30, 8, 0),
            official=True,
            independent_group="official:test",
            quality_score=0.95,
        )
        return [
            Signal(
                title="产业确认事件",
                theme="测试产业",
                symbol="T001",
                company="测试公司",
                source_count=1,
                platform_count=1,
                evidence=[evidence],
            )
        ]


def test_live_scan_deduplicates_evidence(app_context) -> None:
    source = _FakeLiveSource()
    app_context.data_sources._sources[source.name] = source
    app_context.config.sources.setdefault("sources", {})[source.name] = {"enabled": True}
    first = app_context.signals.ingest_enabled_sources()
    second = app_context.signals.ingest_enabled_sources()
    assert first["inserted"] == 1
    assert len(first["batch_candidate_ids"]) == 1
    assert second["inserted"] == 0
    assert second["skipped_duplicates"] == 1
    assert second["batch_candidate_ids"] == first["batch_candidate_ids"]


def test_live_scan_reports_market_price_failure_without_neutral_fallback(
    app_context,
) -> None:
    class FailingAKShare(_FakeLiveSource):
        name = "akshare"

        def price_history(self, *_args, **_kwargs) -> pd.DataFrame:
            raise RuntimeError("upstream price endpoint unavailable")

    with app_context.db.transaction() as conn:
        for table in ("confirmations", "candidates", "evidence", "signals"):
            conn.execute(f"DELETE FROM {table}")
    app_context.config.data["app"]["demo_mode"] = False
    app_context.config.sources["sources"]["akshare"]["enabled"] = True
    app_context.data_sources._sources["akshare"] = FailingAKShare()

    result = app_context.signals.ingest_enabled_sources()

    assert result["inserted"] == 1
    assert result["candidate_count"] == 0
    assert result["batch_candidate_ids"] == []
    assert "真实行情获取失败" in result["errors"]["market_price"]
    assert app_context.db.table_count("candidates") == 0


def test_imported_candidate_metrics_drive_three_gates(app_context, tmp_path: Path) -> None:
    path = tmp_path / "candidate.csv"
    path.write_text(
        "title,theme,symbol,company,source,official,heat_score,confirmation_days,"
        "price_percentile_120d,financial_inflection_score,industry_chain_score\n"
        "上游订单验证,洁净系统,600001,样例公司,交易所,是,20,45,18,82,88\n",
        encoding="utf-8",
    )
    signal = LocalImportDataSource().import_signals(path)[0]
    signal_id = app_context.db.insert_signal(signal)
    app_context.signals.screen_all()
    row = app_context.db.fetch_one(
        "SELECT * FROM candidates WHERE signal_id=?", (signal_id,)
    )
    assert row is not None
    assert row["price_percentile_120d"] == 18
    assert row["financial_inflection_score"] == 82
    assert row["industry_chain_score"] == 88


def test_live_scan_can_fail_when_enabled_sources_return_no_records(
    monkeypatch,
) -> None:
    class ConfigStub:
        @staticmethod
        def get(name: str, default=None):
            return {
                "safety.paper_trading_only": True,
                "safety.broker_execution_enabled": False,
            }.get(name, default)

    result = {
        "enabled_sources": 1,
        "source_counts": {"akshare": 0},
        "errors": {},
    }
    context = SimpleNamespace(
        config=ConfigStub(),
        signals=SimpleNamespace(ingest_enabled_sources=lambda **_kwargs: result),
    )
    monkeypatch.setattr(run_live_scan, "create_context", lambda *_args, **_kwargs: context)

    assert run_live_scan.main(["--fail-if-no-records"]) == 5
