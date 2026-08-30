from __future__ import annotations

import pandas as pd

from app.analytics.event_study import run_event_study
from app.domain.models import BacktestSpec


def frame(values: list[tuple[str, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(values, columns=["date", "open", "close"])


def test_event_uses_next_trading_day_open_and_costs() -> None:
    prices = {
        "AAA": frame([
            ("2026-01-05", 10.0, 10.0),
            ("2026-01-06", 10.0, 10.2),
            ("2026-01-07", 10.2, 11.0),
            ("2026-01-08", 11.0, 11.2),
        ])
    }
    benchmark = frame([
        ("2026-01-05", 100.0, 100.0),
        ("2026-01-06", 100.0, 100.5),
        ("2026-01-07", 100.5, 101.0),
        ("2026-01-08", 101.0, 101.2),
    ])
    events = pd.DataFrame([{"symbol": "AAA", "event_date": "2026-01-05"}])
    spec = BacktestSpec(
        event_type="test",
        holding_days=2,
        commission_bps=3,
        stamp_duty_bps_sell=5,
        slippage_bps_each_side=5,
        minimum_commission_cny=5,
    )
    result, outcomes = run_event_study(events, prices, benchmark, spec)
    outcome = outcomes[0]
    assert str(outcome.entry_date.date()) == "2026-01-06"
    assert str(outcome.exit_date.date()) == "2026-01-07"
    assert outcome.net_return_pct < outcome.gross_return_pct
    assert result.samples == 1
    assert result.holding_days == 2
