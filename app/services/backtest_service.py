from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from app.analytics.event_study import make_demo_events, run_event_study
from app.core.config import AppConfig
from app.core.database import Database
from app.data.registry import DataSourceRegistry
from app.domain.models import BacktestResult, BacktestSpec


class BacktestService:
    def __init__(self, config: AppConfig, db: Database, sources: DataSourceRegistry) -> None:
        self.config = config
        self.db = db
        self.sources = sources

    def run_demo(self, holding_days: int = 10, event_type: str = "演示产业确认事件") -> BacktestResult:
        source = self.sources.get("mock")
        end = date.today()
        start = end - timedelta(days=430)
        symbols = ["D001", "D002", "D003", "D004"]
        prices = {symbol: source.price_history(symbol, start, end) for symbol in symbols}
        benchmark = source.price_history("000300.SH", start, end)
        dates = pd.DatetimeIndex(benchmark["date"])
        events = make_demo_events(symbols, dates, count=28)
        spec = BacktestSpec(
            event_type=event_type,
            holding_days=holding_days,
            benchmark_symbol=str(self.config.get("backtest.benchmark_symbol", "000300.SH")),
            entry_rule="next_open",
            commission_bps=float(self.config.get("backtest.commission_bps", 3.0)),
            stamp_duty_bps_sell=float(self.config.get("backtest.stamp_duty_bps_sell", 5.0)),
            slippage_bps_each_side=float(self.config.get("backtest.slippage_bps_each_side", 5.0)),
            minimum_commission_cny=float(self.config.get("backtest.minimum_commission_cny", 5.0)),
        )
        result, _ = run_event_study(events, prices, benchmark, spec)
        result.notes.insert(0, "当前结果使用内置合成行情，专用于验证回测引擎，不代表历史真实收益。")
        self.db.save_backtest(event_type, spec.model_dump(), result)
        return result
