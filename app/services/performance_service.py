from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from app.core.config import AppConfig
from app.core.database import Database
from app.data.base import DataSourceError
from app.data.registry import DataSourceRegistry
from app.domain.models import PositionBook
from app.services.learning_service import LearningService


class PerformanceLearningService:
    """Capture portfolio/shadow performance and feed due windows into learning."""

    def __init__(
        self,
        config: AppConfig,
        db: Database,
        data_sources: DataSourceRegistry,
        learning: LearningService,
    ) -> None:
        self.config = config
        self.db = db
        self.data_sources = data_sources
        self.learning = learning

    def capture(self, now: datetime | None = None) -> dict[str, Any]:
        observed_at = now or datetime.now()
        rows = [
            *self.db.list_positions(PositionBook.PAPER.value),
            *self.db.list_positions(PositionBook.SHADOW.value),
        ]
        captured = 0
        reviews = 0
        errors: dict[str, str] = {}
        for row in rows:
            try:
                reviews += self._capture_position(row, observed_at)
                captured += 1
            except Exception as exc:
                errors[f"{row['book']}:{row['symbol']}:{row['id']}"] = str(exc)
        proposal = self.learning.propose_weight_update()
        return {
            "positions": len(rows),
            "captured": captured,
            "reviews_created": reviews,
            "weight_proposal": proposal,
            "errors": errors,
        }

    def _capture_position(self, position: dict[str, Any], now: datetime) -> int:
        opened_at = datetime.fromisoformat(str(position["opened_at"]))
        anchor = opened_at.date() - timedelta(days=260)
        source = self._market_source()
        symbol_prices = self._prepare(
            source.price_history(str(position["symbol"]), anchor, now.date())
        )
        benchmark_symbol = str(
            position.get("benchmark_symbol")
            or self.config.get("backtest.benchmark_symbol", "000300.SH")
        )
        benchmark_prices = self._prepare(
            source.price_history(benchmark_symbol, anchor, now.date())
        )
        price = self._price_on_or_before(symbol_prices, now.date())
        benchmark_price = self._price_on_or_before(benchmark_prices, now.date())
        entry_benchmark = position.get("entry_benchmark_price")
        if entry_benchmark is None or float(entry_benchmark) <= 0:
            entry_benchmark = self._price_on_or_after(benchmark_prices, opened_at.date())
        entry_benchmark = float(entry_benchmark)
        entry_price = float(position["entry_price"])
        observed_return = (price / entry_price - 1.0) * 100.0
        benchmark_return = (benchmark_price / entry_benchmark - 1.0) * 100.0
        excess = observed_return - benchmark_return
        drawdown = self._historical_max_drawdown(
            symbol_prices,
            entry_price=entry_price,
            opened_on=opened_at.date(),
            observed_on=now.date(),
        )
        self.db.update_position_market(int(position["id"]), price, entry_benchmark)
        self.db.add_position_snapshot(
            int(position["id"]), now, price, benchmark_price,
            round(observed_return, 6), round(benchmark_return, 6),
            round(excess, 6), round(drawdown, 6),
        )

        windows = [
            int(value) for value in self.config.get(
                "learning.tracking_windows_days", [1, 2, 5, 10, 20, 60]
            )
        ]
        created = 0
        for window in sorted(set(value for value in windows if value > 0)):
            if self.db.performance_review_exists(int(position["id"]), window):
                continue
            target_day = self._window_target_date(
                symbol_prices,
                benchmark_prices,
                opened_on=opened_at.date(),
                observed_on=now.date(),
                window_days=window,
            )
            if target_day is None:
                continue
            window_price = self._price_on_day(symbol_prices, target_day)
            window_benchmark_price = self._price_on_day(benchmark_prices, target_day)
            window_return = (window_price / entry_price - 1.0) * 100.0
            window_benchmark_return = (
                window_benchmark_price / entry_benchmark - 1.0
            ) * 100.0
            event_id = self.learning.register_replay(
                symbol=str(position["symbol"]),
                theme=str(position.get("theme") or "未分类"),
                selected=str(position["book"]) == PositionBook.PAPER.value,
                observed_return_pct=window_return,
                benchmark_return_pct=window_benchmark_return,
                weight_key=str(position.get("weight_key") or "industry_chain"),
            )
            self.db.add_performance_review(
                int(position["id"]), window, now, event_id
            )
            created += 1
        return created

    def _market_source(self):
        if self.config.demo_mode:
            return self.data_sources.get("mock")
        for name in ("tushare", "akshare"):
            cfg = self.config.sources.get("sources", {}).get(name) or {}
            if cfg.get("enabled", False):
                return self.data_sources.get(name)
        raise DataSourceError(
            "非 DEMO 模式未配置真实行情源，绩效学习不会使用 Mock 行情。"
        )

    @staticmethod
    def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty or not {"date", "close"}.issubset(frame.columns):
            raise DataSourceError("行情为空或缺少 date/close 字段")
        result = frame[["date", "close"]].copy()
        result["date"] = pd.to_datetime(result["date"]).dt.normalize()
        result = result.dropna().sort_values("date").drop_duplicates("date", keep="last")
        if result.empty:
            raise DataSourceError("行情没有有效日期和收盘价")
        return result

    @staticmethod
    def _price_on_or_before(frame: pd.DataFrame, day: date) -> float:
        rows = frame[frame["date"] <= pd.Timestamp(day)]
        if rows.empty:
            raise DataSourceError(f"{day} 及以前没有行情")
        return float(rows.iloc[-1]["close"])

    @staticmethod
    def _price_on_or_after(frame: pd.DataFrame, day: date) -> float:
        rows = frame[frame["date"] >= pd.Timestamp(day)]
        if rows.empty:
            raise DataSourceError(f"{day} 及以后没有行情")
        return float(rows.iloc[0]["close"])

    @staticmethod
    def _price_on_day(frame: pd.DataFrame, day: date) -> float:
        rows = frame[frame["date"] == pd.Timestamp(day)]
        if rows.empty:
            raise DataSourceError(f"{day} 没有行情")
        return float(rows.iloc[-1]["close"])

    @staticmethod
    def _window_target_date(
        symbol_prices: pd.DataFrame,
        benchmark_prices: pd.DataFrame,
        *,
        opened_on: date,
        observed_on: date,
        window_days: int,
    ) -> date | None:
        """Return the Nth common trading session after the entry session."""

        if window_days <= 0:
            return None
        symbol_days = {
            value.date()
            for value in symbol_prices["date"]
            if opened_on <= value.date() <= observed_on
        }
        benchmark_days = {
            value.date()
            for value in benchmark_prices["date"]
            if opened_on <= value.date() <= observed_on
        }
        common_days = sorted(symbol_days & benchmark_days)
        if len(common_days) <= window_days:
            return None
        return common_days[window_days]

    @staticmethod
    def _historical_max_drawdown(
        frame: pd.DataFrame,
        *,
        entry_price: float,
        opened_on: date,
        observed_on: date,
    ) -> float:
        """Calculate the worst peak-to-trough decline observed since entry."""

        rows = frame[
            (frame["date"] >= pd.Timestamp(opened_on))
            & (frame["date"] <= pd.Timestamp(observed_on))
        ]
        prices = [entry_price, *(float(value) for value in rows["close"])]
        peak = prices[0]
        maximum_drawdown = 0.0
        for value in prices:
            peak = max(peak, value)
            maximum_drawdown = min(maximum_drawdown, (value / peak - 1.0) * 100.0)
        return maximum_drawdown
