from __future__ import annotations

from datetime import datetime
from time import mktime
from typing import Any

from app.data.base import DataSource, DataSourceError
from app.domain.models import Evidence, Signal, SourceKind


class RSSDataSource(DataSource):
    name = "rss"

    def __init__(self, feeds: list[str] | None = None) -> None:
        self.feeds = feeds or []

    @staticmethod
    def _feedparser():
        try:
            import feedparser
        except ImportError as exc:
            raise DataSourceError("未安装 feedparser") from exc
        return feedparser

    def health_check(self) -> dict[str, Any]:
        try:
            self._feedparser()
            return {"source_name": self.name, "status": "已加载", "latency_ms": 0,
                    "last_success_at": datetime.now(), "last_error": "",
                    "records_today": 0, "quality_score": 0.72}
        except Exception as exc:
            return {"source_name": self.name, "status": "异常", "latency_ms": 0,
                    "last_success_at": None, "last_error": str(exc),
                    "records_today": 0, "quality_score": 0.0}

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        parser = self._feedparser()
        now = datetime.now()
        result: list[Signal] = []
        for feed_number, url in enumerate(self.feeds, start=1):
            feed = parser.parse(url)
            if bool(getattr(feed, "bozo", False)):
                exception = getattr(feed, "bozo_exception", None)
                error_type = type(exception).__name__ if exception else "ParseError"
                raise DataSourceError(
                    f"RSS 订阅 #{feed_number} 解析失败（{error_type}）"
                )
            for entry in feed.entries[:50]:
                published_struct = getattr(entry, "published_parsed", None)
                published = datetime.fromtimestamp(mktime(published_struct)) if published_struct else now
                if since and published < since:
                    continue
                result.append(Signal(
                    title=str(getattr(entry, "title", "")), theme="RSS",
                    summary=str(getattr(entry, "summary", "")), captured_at=now,
                    source_count=1, platform_count=1,
                    evidence=[Evidence(
                        source_name=str(getattr(feed.feed, "title", "RSS")),
                        source_kind=SourceKind.NEWS,
                        title=str(getattr(entry, "title", "")),
                        url=str(getattr(entry, "link", "")), published_at=published,
                        independent_group=str(getattr(feed.feed, "link", url)),
                        excerpt=str(getattr(entry, "summary", "")), quality_score=0.70,
                    )], tags=["RSS"],
                ))
        return result
