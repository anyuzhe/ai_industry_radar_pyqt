from __future__ import annotations

import os
from datetime import date, datetime
from typing import Any

import pandas as pd

from app.data.base import DataSource, DataSourceError


class TushareDataSource(DataSource):
    name = "tushare"

    def __init__(self, token: str | None = None) -> None:
        self.token = token or os.getenv("TUSHARE_TOKEN", "")

    def _pro(self):
        if not self.token:
            raise DataSourceError("未设置 TUSHARE_TOKEN")
        try:
            import tushare as ts
        except ImportError as exc:
            raise DataSourceError("未安装 tushare") from exc
        return ts.pro_api(self.token)

    def health_check(self) -> dict[str, Any]:
        try:
            self._pro()
            return {"source_name": self.name, "status": "已配置", "latency_ms": 0,
                    "last_success_at": datetime.now(), "last_error": "",
                    "records_today": 0, "quality_score": 0.88}
        except Exception as exc:
            return {"source_name": self.name, "status": "未配置", "latency_ms": 0,
                    "last_success_at": None, "last_error": str(exc),
                    "records_today": 0, "quality_score": 0.0}

    def price_history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        pro = self._pro()
        if "." in symbol:
            code = symbol
        elif symbol.startswith(("4", "8")):
            code = f"{symbol}.BJ"
        elif symbol.startswith(("0", "1", "2", "3")):
            code = f"{symbol}.SZ"
        else:
            code = f"{symbol}.SH"
        raw = pro.daily(
            ts_code=code,
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
        )
        if raw.empty:
            return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
        frame = raw.rename(columns={"trade_date": "date", "vol": "volume"}).copy()
        frame["date"] = pd.to_datetime(frame["date"])
        return frame.sort_values("date")[["date", "open", "high", "low", "close", "volume"]]
