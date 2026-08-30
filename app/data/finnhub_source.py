from __future__ import annotations

import os
import time
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.data.base import DataSource, DataSourceError
from app.domain.models import Evidence, Signal, SourceKind


class FinnhubDataSource(DataSource):
    name = "finnhub"

    def __init__(self, api_key: str | None = None,
                 base_url: str = "https://finnhub.io/api/v1") -> None:
        self.api_key = api_key or os.getenv("FINNHUB_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        if not self.api_key:
            raise DataSourceError("未设置 FINNHUB_API_KEY")
        params = {**params, "token": self.api_key}
        with httpx.Client(timeout=30) as client:
            response = client.get(f"{self.base_url}/{path.lstrip('/')}", params=params)
            response.raise_for_status()
            return response.json()

    def health_check(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            self._get("news", {"category": "general", "minId": 0})
            return {"source_name": self.name, "status": "正常",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "last_success_at": datetime.now(), "last_error": "",
                    "records_today": 0, "quality_score": 0.82}
        except Exception as exc:
            return {"source_name": self.name, "status": "异常",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "last_success_at": None, "last_error": str(exc),
                    "records_today": 0, "quality_score": 0.0}

    def market_news(self, category: str = "general") -> list[dict[str, Any]]:
        value = self._get("news", {"category": category, "minId": 0})
        return value if isinstance(value, list) else []

    def social_sentiment(self, symbol: str, days: int = 7) -> dict[str, Any]:
        to_date = datetime.now().date()
        from_date = to_date - timedelta(days=days)
        value = self._get("stock/social-sentiment", {
            "symbol": symbol, "from": from_date.isoformat(), "to": to_date.isoformat()
        })
        return value if isinstance(value, dict) else {}

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        result: list[Signal] = []
        for item in self.market_news()[:30]:
            published = datetime.fromtimestamp(int(item.get("datetime", 0) or 0))
            if since and published < since:
                continue
            headline = str(item.get("headline") or "")
            result.append(Signal(
                title=headline,
                theme="全球市场新闻",
                summary=str(item.get("summary") or ""),
                captured_at=datetime.now(),
                source_count=1,
                platform_count=1,
                evidence=[Evidence(
                    source_name=str(item.get("source") or "Finnhub"),
                    source_kind=SourceKind.NEWS,
                    title=headline,
                    url=str(item.get("url") or ""),
                    published_at=published,
                    independent_group=str(item.get("source") or "finnhub-news"),
                    excerpt=str(item.get("summary") or ""),
                    quality_score=0.72,
                    raw=item,
                )],
                tags=["全球新闻"],
            ))
        return result
