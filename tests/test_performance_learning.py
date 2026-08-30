from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from app.data.base import DataSource
from app.domain.models import Candidate, Position, PositionBook, Signal
from app.services.learning_service import LearningService
from app.services.performance_service import PerformanceLearningService
from app.services.portfolio_service import PortfolioService


OPENED_AT = datetime(2026, 8, 17, 9, 30)
OBSERVED_AT = datetime(2026, 8, 24, 16, 0)


class _FixedMarketSource(DataSource):
    name = "fixed_market"

    def health_check(self) -> dict[str, object]:
        return {"source_name": self.name, "status": "正常"}

    def price_history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        del start, end
        trading_days = list(pd.bdate_range(OPENED_AT.date(), OBSERVED_AT.date()))
        if symbol == "000300.SH":
            closes = [100.0, 100.0, 100.0, 100.0, 100.0, 100.0]
        elif symbol == "600001.SH":
            # 1/2/5-session returns are +10%, -10% and -20%. The 120 -> 80
            # decline also proves max drawdown is historical, not just entry-to-now.
            closes = [100.0, 110.0, 90.0, 120.0, 84.0, 80.0]
        else:
            closes = [20.0, 20.5, 21.0, 21.5, 21.8, 22.0]
        return pd.DataFrame(
            {
                "date": trading_days,
                "close": closes,
            }
        )


def _clear_learning_graph(app_context) -> None:
    with app_context.db.transaction() as conn:
        for table in (
            "performance_reviews",
            "position_snapshots",
            "positions",
            "learning_weight_versions",
            "learning_events",
        ):
            conn.execute(f"DELETE FROM {table}")


def _clear_candidate_graph(app_context) -> None:
    with app_context.db.transaction() as conn:
        for table in (
            "performance_reviews",
            "position_snapshots",
            "positions",
            "confirmations",
            "candidates",
            "evidence",
            "signals",
        ):
            conn.execute(f"DELETE FROM {table}")


def _add_filtered_candidate(app_context, symbol: str = "600001.SH") -> int:
    signal_id = app_context.db.insert_signal(
        Signal(
            title="影子组合候选",
            theme="半导体设备",
            symbol=symbol,
            company="样例科技",
        )
    )
    return app_context.db.upsert_candidate(
        Candidate(
            signal_id=signal_id,
            symbol=symbol,
            company="样例科技",
            industry="半导体设备",
            thesis="因规则过滤而进入影子跟踪",
            confirmation_date=date.today() + timedelta(days=30),
            confirmation_type="订单验证",
            price_percentile_120d=55,
            theme_heat=30,
            financial_inflection_score=60,
            industry_chain_score=70,
            evidence_quality_score=80,
            crowding_score=20,
            status="观察池：未通过三道闸门",
        )
    )


def test_shadow_portfolio_is_idempotent_with_real_price_observations(app_context) -> None:
    _clear_candidate_graph(app_context)
    candidate_id = _add_filtered_candidate(app_context)
    app_context.data_sources._sources["mock"] = _FixedMarketSource()
    service = PortfolioService(
        app_context.config, app_context.db, app_context.data_sources
    )

    first = service.sync_shadow_candidates([candidate_id])
    second = service.sync_shadow_candidates([candidate_id])

    assert first == {"created": 1, "skipped": 0, "errors": {}}
    assert second == {"created": 0, "skipped": 1, "errors": {}}
    positions = app_context.db.list_positions(PositionBook.SHADOW.value)
    assert len(positions) == 1
    assert positions[0]["source_candidate_id"] == candidate_id
    assert positions[0]["entry_price"] == 80.0
    assert positions[0]["entry_benchmark_price"] == 100.0


def test_non_demo_without_real_prices_reports_error_and_creates_no_shadow_position(
    app_context, monkeypatch
) -> None:
    _clear_candidate_graph(app_context)
    candidate_id = _add_filtered_candidate(app_context)
    app_context.config.data["app"]["demo_mode"] = False
    configured = app_context.config.sources["sources"]
    configured["mock"]["enabled"] = True
    configured["tushare"]["enabled"] = False
    configured["akshare"]["enabled"] = False

    def unexpected_mock_call(*_args, **_kwargs):
        pytest.fail("非 DEMO 影子组合调用了 Mock 行情")

    monkeypatch.setattr(
        app_context.data_sources.get("mock"), "price_history", unexpected_mock_call
    )
    service = PortfolioService(
        app_context.config, app_context.db, app_context.data_sources
    )
    result = service.sync_shadow_candidates([candidate_id])

    assert result["created"] == 0
    assert result["skipped"] == 0
    assert "000300.SH" in result["errors"]
    assert "600001.SH" in result["errors"]
    assert "不会使用 Mock 行情" in result["errors"]["600001.SH"]
    assert app_context.db.list_positions(PositionBook.SHADOW.value) == []


def test_performance_windows_are_idempotent_and_weights_need_manual_activation(
    app_context,
) -> None:
    _clear_learning_graph(app_context)
    app_context.config.data["learning"] = {
        "tracking_windows_days": [1, 2, 5, 5],
        "minimum_samples_for_proposal": 1,
        "excess_threshold_pct": 5.0,
        "max_weight_step_per_version": 0.04,
        "minimum_weight": 0.03,
    }
    app_context.data_sources._sources["mock"] = _FixedMarketSource()
    position_id = app_context.db.add_position(
        Position(
            book=PositionBook.PAPER,
            symbol="600001.SH",
            company="样例科技",
            quantity=1,
            entry_price=100.0,
            current_price=100.0,
            opened_at=OPENED_AT,
            thesis="验证绩效学习闭环",
            theme="半导体设备",
            weight_key="industry_chain",
            benchmark_symbol="000300.SH",
            entry_benchmark_price=100.0,
        )
    )
    learning = LearningService(app_context.db, app_context.config)
    service = PerformanceLearningService(
        app_context.config,
        app_context.db,
        app_context.data_sources,
        learning,
    )

    first = service.capture(now=OBSERVED_AT)
    assert first["captured"] == 1
    assert first["reviews_created"] == 3
    assert first["errors"] == {}
    assert first["weight_proposal"] is not None
    assert first["weight_proposal"]["status"] == "proposed"
    assert app_context.db.active_weights() is None
    assert len(app_context.db.list_position_snapshots(position_id)) == 1
    assert len(app_context.db.list_performance_reviews()) == 3
    assert len(app_context.db.list_learning_events()) == 3
    snapshot = app_context.db.list_position_snapshots(position_id)[0]
    assert snapshot["drawdown_pct"] == pytest.approx(-33.333333, abs=1e-6)
    assert sorted(
        float(row["observed_return_pct"])
        for row in app_context.db.list_learning_events()
    ) == pytest.approx([-20.0, -10.0, 10.0])
    assert first["weight_proposal"]["sample_count"] == 2

    second = service.capture(now=OBSERVED_AT)
    assert second["captured"] == 1
    assert second["reviews_created"] == 0
    assert second["weight_proposal"] is None
    assert len(app_context.db.list_position_snapshots(position_id)) == 1
    assert len(app_context.db.list_performance_reviews()) == 3
    assert len(app_context.db.list_learning_events()) == 3
    assert len(app_context.db.list_weight_versions()) == 1
    assert app_context.db.active_weights() is None

    activated = learning.activate_latest_proposal()
    assert activated["status"] == "active"
    assert app_context.db.active_weights() == activated["weights"]


def test_weight_versions_consume_only_new_events_and_supersede_old_versions(
    app_context,
) -> None:
    _clear_learning_graph(app_context)
    app_context.config.data["learning"] = {
        "minimum_samples_for_proposal": 1,
        "excess_threshold_pct": 5.0,
        "max_weight_step_per_version": 0.04,
        "minimum_weight": 0.03,
    }
    learning = LearningService(app_context.db, app_context.config)

    learning.register_replay(
        symbol="600001.SH",
        theme="半导体设备",
        selected=False,
        observed_return_pct=10.0,
        benchmark_return_pct=0.0,
        weight_key="industry_chain",
    )
    first = learning.propose_weight_update()
    assert first is not None
    assert first["status"] == "proposed"
    assert first["sample_count"] == 1

    learning.register_replay(
        symbol="600002.SH",
        theme="半导体设备",
        selected=False,
        observed_return_pct=12.0,
        benchmark_return_pct=0.0,
        weight_key="industry_chain",
    )
    second = learning.propose_weight_update()
    assert second is not None
    assert second["sample_count"] == 2

    # The second version starts from version 1 and applies only the one new +0.02
    # event. Reapplying both historical events would produce a different value.
    expected = dict(first["weights"])
    expected["industry_chain"] += 0.02
    total = sum(expected.values())
    expected = {key: round(value / total, 6) for key, value in expected.items()}
    assert second["weights"] == expected
    assert learning.propose_weight_update() is None

    versions = app_context.db.list_weight_versions()
    assert [row["status"] for row in versions] == ["proposed", "superseded"]
    assert app_context.db.active_weights() is None

    active_second = learning.activate_latest_proposal()
    assert active_second["status"] == "active"
    learning.register_replay(
        symbol="600003.SH",
        theme="半导体设备",
        selected=True,
        observed_return_pct=-15.0,
        benchmark_return_pct=0.0,
        weight_key="industry_chain",
    )
    third = learning.propose_weight_update()
    assert third is not None
    assert third["status"] == "proposed"
    assert third["sample_count"] == 3

    activated_third = learning.activate_latest_proposal()
    assert activated_third["status"] == "active"
    final_versions = app_context.db.list_weight_versions()
    assert [row["status"] for row in final_versions] == [
        "active",
        "superseded",
        "superseded",
    ]
    assert app_context.db.active_weights() == activated_third["weights"]
