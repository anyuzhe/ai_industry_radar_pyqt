from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Any

import httpx

from app.data.base import DataSource, DataSourceError
from app.domain.models import Evidence, Signal, SourceKind


class NewsNowDataSource(DataSource):
    """Adapter for a self-hosted NewsNow-compatible endpoint.

    NewsNow deployments can expose different routes across versions. The endpoint
    path is therefore configurable rather than hard-coded as an undocumented public API.
    """

    name = "newsnow"

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 endpoint: str = "/api/s", source_ids: list[str] | None = None) -> None:
        self.base_url = (base_url or os.getenv("NEWSNOW_BASE_URL", "")).rstrip("/")
        self.api_key = api_key or os.getenv("NEWSNOW_API_KEY", "")
        self.endpoint = endpoint
        self.source_ids = source_ids or []

    def _fetch(self, source_id: str) -> Any:
        if not self.base_url:
            raise DataSourceError("未设置 NEWSNOW_BASE_URL")
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        with httpx.Client(timeout=30) as client:
            response = client.get(
                f"{self.base_url}{self.endpoint}", params={"id": source_id}, headers=headers
            )
            response.raise_for_status()
            return response.json()

    def health_check(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            if not self.base_url:
                raise DataSourceError("NEWSNOW_BASE_URL 未配置")
            with httpx.Client(timeout=10) as client:
                response = client.get(self.base_url)
                response.raise_for_status()
            return {"source_name": self.name, "status": "可访问",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "last_success_at": datetime.now(), "last_error": "",
                    "records_today": 0, "quality_score": 0.60}
        except Exception as exc:
            return {"source_name": self.name, "status": "异常",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "last_success_at": None, "last_error": str(exc),
                    "records_today": 0, "quality_score": 0.0}

    def hotlist(self, source_id: str) -> list[dict[str, Any]]:
        body = self._fetch(source_id)
        if isinstance(body, list):
            return body
        if isinstance(body, dict):
            for key in ("items", "data", "news"):
                value = body.get(key)
                if isinstance(value, list):
                    return value
        return []


    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        del since  # Most hot-list endpoints do not expose a stable timestamp filter.
        if not self.source_ids:
            raise DataSourceError("NewsNow 已启用，但未配置 source_ids")
        return self.fetch_signals_from_sources(self.source_ids)

    def fetch_signals_from_sources(self, source_ids: list[str]) -> list[Signal]:
        now = datetime.now()
        result: list[Signal] = []
        for source_id in source_ids:
            for item in self.hotlist(source_id):
                title = str(item.get("title") or item.get("name") or "")
                if not title:
                    continue
                result.append(Signal(
                    title=title, theme="热榜候选", summary="热榜仅用于拥挤度与主题年龄分析。",
                    captured_at=now, source_count=1, platform_count=1,
                    evidence=[Evidence(
                        source_name=source_id, source_kind=SourceKind.SOCIAL,
                        title=title, url=str(item.get("url") or item.get("link") or ""),
                        published_at=now, independent_group=f"hotlist:{source_id}",
                        excerpt=str(item.get("description") or ""), quality_score=0.55,
                        raw=item,
                    )], tags=["热榜", "拥挤度输入"],
                ))
        return result
