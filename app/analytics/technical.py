from __future__ import annotations

import numpy as np
import pandas as pd


REQUIRED_PRICE_COLUMNS = {"open", "high", "low", "close", "volume"}


def normalize_price_frame(frame: pd.DataFrame) -> pd.DataFrame:
    missing = REQUIRED_PRICE_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"行情字段缺失：{sorted(missing)}")
    result = frame.copy()
    if "date" in result.columns:
        result["date"] = pd.to_datetime(result["date"])
        result = result.sort_values("date").set_index("date")
    else:
        result = result.sort_index()
    for col in REQUIRED_PRICE_COLUMNS:
        result[col] = pd.to_numeric(result[col], errors="coerce")
    return result.dropna(subset=["open", "high", "low", "close"])


def add_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    result = normalize_price_frame(frame)
    close = result["close"]
    result["sma5"] = close.rolling(5).mean()
    result["sma20"] = close.rolling(20).mean()
    result["sma60"] = close.rolling(60).mean()
    result["ema12"] = close.ewm(span=12, adjust=False).mean()
    result["ema26"] = close.ewm(span=26, adjust=False).mean()
    result["macd"] = result["ema12"] - result["ema26"]
    result["macd_signal"] = result["macd"].ewm(span=9, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    result["rsi14"] = 100 - (100 / (1 + rs))
    previous_close = close.shift(1)
    true_range = pd.concat([
        result["high"] - result["low"],
        (result["high"] - previous_close).abs(),
        (result["low"] - previous_close).abs(),
    ], axis=1).max(axis=1)
    result["atr14"] = true_range.rolling(14).mean()
    lookback_low = close.rolling(120, min_periods=20).min()
    lookback_high = close.rolling(120, min_periods=20).max()
    result["price_percentile_120d"] = (
        (close - lookback_low) / (lookback_high - lookback_low).replace(0, np.nan) * 100
    )
    result["volume_ratio_5_20"] = (
        result["volume"].rolling(5).mean() / result["volume"].rolling(20).mean().replace(0, np.nan)
    )
    return result


def technical_snapshot(frame: pd.DataFrame) -> dict[str, float | str]:
    data = add_indicators(frame)
    if data.empty:
        raise ValueError("行情为空")
    last = data.iloc[-1]
    close = float(last["close"])
    sma20 = float(last["sma20"]) if pd.notna(last["sma20"]) else close
    sma60 = float(last["sma60"]) if pd.notna(last["sma60"]) else close
    trend = "上行" if close > sma20 > sma60 else "下行" if close < sma20 < sma60 else "震荡"
    return {
        "close": round(close, 3),
        "sma20": round(sma20, 3),
        "sma60": round(sma60, 3),
        "rsi14": round(float(last["rsi14"]), 2) if pd.notna(last["rsi14"]) else 50.0,
        "atr14": round(float(last["atr14"]), 3) if pd.notna(last["atr14"]) else 0.0,
        "price_percentile_120d": round(float(last["price_percentile_120d"]), 2)
        if pd.notna(last["price_percentile_120d"]) else 50.0,
        "volume_ratio_5_20": round(float(last["volume_ratio_5_20"]), 2)
        if pd.notna(last["volume_ratio_5_20"]) else 1.0,
        "trend": trend,
    }
