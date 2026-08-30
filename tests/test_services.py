from __future__ import annotations

from app.domain.models import PositionBook


def test_demo_backtest_and_portfolios(app_context) -> None:
    result = app_context.backtests.run_demo(holding_days=10)
    assert result.samples > 0
    assert len(result.equity_curve) == result.samples
    assert "合成行情" in result.notes[0]
    assert app_context.db.table_count("backtest_runs") == 1
    assert len(app_context.db.list_positions(PositionBook.PAPER.value)) >= 1
    assert len(app_context.db.list_positions(PositionBook.SHADOW.value)) >= 1
