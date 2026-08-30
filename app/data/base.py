from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any

import pandas as pd

from app.domain.models import Signal


class DataSourceError(RuntimeError):
    pass


class DataSource(ABC):
    name: str

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        raise NotImplementedError

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        return []

    def price_history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        raise DataSourceError(f"{self.name} does not provide price history")
