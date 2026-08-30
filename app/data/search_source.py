from __future__ import annotations

import os
from typing import Any

import httpx

from app.data.base import DataSourceError


class GoogleCustomSearch:
    def __init__(self, api_key: str | None = None, engine_id: str | None = None) -> None:
        self.api_key = api_key or os.getenv("GOOGLE_CSE_API_KEY", "")
        self.engine_id = engine_id or os.getenv("GOOGLE_CSE_ENGINE_ID", "")

    def search(self, query: str, num: int = 10) -> list[dict[str, Any]]:
        if not self.api_key or not self.engine_id:
            raise DataSourceError("未设置 GOOGLE_CSE_API_KEY / GOOGLE_CSE_ENGINE_ID")
        with httpx.Client(timeout=30) as client:
            response = client.get(
                "https://www.googleapis.com/customsearch/v1",
                params={"key": self.api_key, "cx": self.engine_id, "q": query, "num": min(num, 10)},
            )
            response.raise_for_status()
            body = response.json()
        return [{
            "title": item.get("title", ""), "url": item.get("link", ""),
            "snippet": item.get("snippet", ""), "source": "Google CSE",
        } for item in body.get("items", [])]


class SerperSearch:
    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.getenv("SERPER_API_KEY", "")

    def search(self, query: str, num: int = 10) -> list[dict[str, Any]]:
        if not self.api_key:
            raise DataSourceError("未设置 SERPER_API_KEY")
        with httpx.Client(timeout=30) as client:
            response = client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"q": query, "num": num},
            )
            response.raise_for_status()
            body = response.json()
        return [{
            "title": item.get("title", ""), "url": item.get("link", ""),
            "snippet": item.get("snippet", ""), "source": "Serper",
        } for item in body.get("organic", [])]
