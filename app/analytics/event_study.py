from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd

from app.domain.models import BacktestResult, BacktestSpec


@dataclass(frozen=True)
class EventOutcome:
    symbol: str
    event_date: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    gross_return_pct: float
    net_return_pct: float
    benchmark_return_pct: float
    excess_return_pct: float


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    if "date" in frame.columns:
        data = frame.copy()
        data["date"] = pd.to_datetime(data["date"])
        data = data.sort_values("date").set_index("date")
    else:
        data = frame.copy()
        data.index = pd.to_datetime(data.index)
        data = data.sort_index()
    for column in ("open", "close"):
        if column not in data.columns:
            raise ValueError(f"行情缺少字段 {column}")
    return data


def run_event_study(
    events: pd.DataFrame,
    prices: dict[str, pd.DataFrame],
    benchmark: pd.DataFrame,
    spec: BacktestSpec,
    notional_cny: float = 100_000.0,
) -> tuple[BacktestResult, list[EventOutcome]]:
    if not {"symbol", "event_date"}.issubset(events.columns):
        raise ValueError("事件数据至少需要 symbol 和 event_date")
    benchmark_data = _prepare(benchmark)
    outcomes: list[EventOutcome] = []
    for row in events.to_dict(orient="records"):
        symbol = str(row["symbol"])
        if symbol not in prices:
            continue
        data = _prepare(prices[symbol])
        event_date = pd.Timestamp(row["event_date"]).normalize()
        entry_candidates = data.index[data.index > event_date]
        if len(entry_candidates) == 0:
            continue
        entry_date = entry_candidates[0]
        entry_pos = data.index.get_loc(entry_date)
        exit_pos = entry_pos + spec.holding_days - 1
        if exit_pos >= len(data):
            continue
        exit_date = data.index[exit_pos]
        entry_price = float(data.loc[entry_date, "open"])
        exit_price = float(data.loc[exit_date, "close"])
        gross = exit_price / entry_price - 1

        buy_value = notional_cny
        shares = max(1, int(buy_value / entry_price))
        actual_notional = shares * entry_price
        commission_buy = max(
            spec.minimum_commission_cny,
            actual_notional * spec.commission_bps / 10_000,
        )
        sell_value = shares * exit_price
        commission_sell = max(
            spec.minimum_commission_cny,
            sell_value * spec.commission_bps / 10_000,
        )
        stamp_duty = sell_value * spec.stamp_duty_bps_sell / 10_000
        slippage = (actual_notional + sell_value) * spec.slippage_bps_each_side / 10_000
        net = (sell_value - actual_notional - commission_buy - commission_sell - stamp_duty - slippage) / actual_notional

        bench_entries = benchmark_data.index[benchmark_data.index >= entry_date]
        bench_exits = benchmark_data.index[benchmark_data.index >= exit_date]
        if len(bench_entries) == 0 or len(bench_exits) == 0:
            continue
        bench_entry_date = bench_entries[0]
        bench_exit_date = bench_exits[0]
        bench_return = (
            float(benchmark_data.loc[bench_exit_date, "close"])
            / float(benchmark_data.loc[bench_entry_date, "open"])
            - 1
        )
        outcomes.append(EventOutcome(
            symbol=symbol, event_date=event_date, entry_date=entry_date, exit_date=exit_date,
            gross_return_pct=gross * 100, net_return_pct=net * 100,
            benchmark_return_pct=bench_return * 100,
            excess_return_pct=(net - bench_return) * 100,
        ))

    if not outcomes:
        raise ValueError("没有可计算的事件样本，请检查日期和行情覆盖范围")
    returns = np.array([item.net_return_pct / 100 for item in outcomes], dtype=float)
    benchmark_returns = np.array([item.benchmark_return_pct / 100 for item in outcomes], dtype=float)
    excess = returns - benchmark_returns
    equity = np.cumprod(1 + returns)
    bench_curve = np.cumprod(1 + benchmark_returns)
    running_peak = np.maximum.accumulate(equity)
    drawdown = equity / running_peak - 1
    result = BacktestResult(
        name=spec.event_type,
        samples=len(outcomes),
        holding_days=spec.holding_days,
        win_rate_vs_benchmark=round(float((excess > 0).mean() * 100), 2),
        mean_return_pct=round(float(returns.mean() * 100), 3),
        median_return_pct=round(float(np.median(returns) * 100), 3),
        mean_excess_pct=round(float(excess.mean() * 100), 3),
        median_excess_pct=round(float(np.median(excess) * 100), 3),
        max_drawdown_pct=round(float(drawdown.min() * 100), 3),
        equity_curve=[round(float(item), 6) for item in equity],
        benchmark_curve=[round(float(item), 6) for item in bench_curve],
        notes=[
            "事件日之后的下一个交易日开盘入场，避免使用事件日收盘后才可知的信息。",
            "已计入佣金、卖出印花税、双边滑点和最低佣金。",
            "多个事件可能重叠；本模块是事件研究，不等同于可直接执行的组合回测。",
        ],
    )
    return result, outcomes


def make_demo_events(symbols: Iterable[str], dates: pd.DatetimeIndex, count: int = 24) -> pd.DataFrame:
    symbols = list(symbols)
    if not symbols or len(dates) < 40:
        raise ValueError("演示事件需要至少一个标的和40个交易日")
    valid = dates[10:-25]
    indices = np.linspace(0, len(valid) - 1, min(count, len(valid)), dtype=int)
    rows = [
        {"symbol": symbols[index % len(symbols)], "event_date": valid[value], "event_type": "演示产业确认"}
        for index, value in enumerate(indices)
    ]
    return pd.DataFrame(rows)
