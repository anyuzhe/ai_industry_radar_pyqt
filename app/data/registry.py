from __future__ import annotations

import os
from typing import Any

from app.core.config import AppConfig
from app.core.secrets import get_secret
from app.data.akshare_source import AKShareDataSource
from app.data.finnhub_source import FinnhubDataSource
from app.data.local_import import LocalImportDataSource
from app.data.mock_source import MockDataSource
from app.data.newsnow_source import NewsNowDataSource
from app.data.rss_source import RSSDataSource
from app.data.search_source import GoogleCustomSearch, SerperSearch
from app.data.tushare_source import TushareDataSource


class DataSourceRegistry:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        configured = config.sources.get("sources", {})

        def cfg(name: str) -> dict[str, Any]:
            value = configured.get(name) or {}
            return value if isinstance(value, dict) else {}

        def env_value(item: dict[str, Any], field: str, default: str = "") -> str:
            env_name = str(item.get(field, ""))
            if not env_name:
                return default
            if field in {"api_key_env", "token_env"}:
                return get_secret(env_name) or default
            return os.getenv(env_name, default)

        finnhub_cfg = cfg("finnhub")
        newsnow_cfg = cfg("newsnow")
        rss_cfg = cfg("rss")
        akshare_cfg = cfg("akshare")
        feeds = list(rss_cfg.get("feeds") or [])
        feeds_env = env_value(rss_cfg, "feeds_env")
        if feeds_env:
            feeds.extend(part.strip() for part in feeds_env.split(",") if part.strip())
        source_ids = list(newsnow_cfg.get("source_ids") or [])
        source_ids_env = env_value(newsnow_cfg, "source_ids_env")
        if source_ids_env:
            source_ids.extend(part.strip() for part in source_ids_env.split(",") if part.strip())

        self._sources = {
            "mock": MockDataSource(),
            "local_import": LocalImportDataSource(),
            "akshare": AKShareDataSource(
                max_announcements_per_scan=int(
                    akshare_cfg.get("max_announcements_per_scan", 12)
                ),
                max_announcement_lookback_days=int(
                    akshare_cfg.get("max_announcement_lookback_days", 3)
                ),
                quality_score=float(akshare_cfg.get("quality", 0.88)),
                announcement_keywords=list(
                    akshare_cfg.get("announcement_keywords") or []
                ),
            ),
            "tushare": TushareDataSource(token=env_value(cfg("tushare"), "token_env")),
            "finnhub": FinnhubDataSource(
                api_key=env_value(finnhub_cfg, "api_key_env"),
                base_url=env_value(
                    finnhub_cfg, "base_url_env", str(finnhub_cfg.get("base_url", "https://finnhub.io/api/v1"))
                ),
            ),
            "newsnow": NewsNowDataSource(
                base_url=env_value(newsnow_cfg, "base_url_env"),
                api_key=env_value(newsnow_cfg, "api_key_env"),
                endpoint=str(newsnow_cfg.get("endpoint", "/api/s")),
                source_ids=list(dict.fromkeys(source_ids)),
            ),
            "rss": RSSDataSource(feeds=list(dict.fromkeys(feeds))),
        }
        self._search_clients = {
            "google_cse": GoogleCustomSearch(
                api_key=env_value(cfg("google_cse"), "api_key_env"),
                engine_id=env_value(cfg("google_cse"), "engine_id_env"),
            ),
            "serper": SerperSearch(api_key=env_value(cfg("serper"), "api_key_env")),
        }

    def get(self, name: str):
        if name not in self._sources:
            raise KeyError(f"未知数据源：{name}")
        return self._sources[name]

    def get_search(self, name: str):
        if name not in self._search_clients:
            raise KeyError(f"未知搜索源：{name}")
        return self._search_clients[name]

    def enabled(self):
        return [
            self.get(name)
            for name in self.config.enabled_source_names()
            if name in self._sources
            and (self.config.demo_mode or name != "mock")
        ]

    def enabled_ingest_sources(self):
        return [source for source in self.enabled() if source.name not in {"mock", "local_import"}]

    def health_rows(self) -> list[dict[str, object]]:
        rows = []
        configured = self.config.sources.get("sources", {})
        for name, source in self._sources.items():
            enabled = bool((configured.get(name) or {}).get("enabled", False))
            if name == "mock" and not self.config.demo_mode:
                enabled = False
            if enabled:
                row = source.health_check()
            else:
                row = {
                    "source_name": name,
                    "status": (
                        "非 DEMO 安全禁用"
                        if name == "mock" and not self.config.demo_mode
                        else "未启用"
                    ),
                    "latency_ms": 0,
                    "last_success_at": None,
                    "last_error": "",
                    "records_today": 0,
                    "quality_score": float((configured.get(name) or {}).get("quality", 0)),
                }
            row["enabled"] = enabled
            rows.append(row)
        return rows
