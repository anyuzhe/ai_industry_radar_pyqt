from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.data.base import DataSource, DataSourceError
from app.domain.models import Evidence, Signal, SourceKind


_TRUE_VALUES = {"1", "true", "yes", "y", "on", "是", "真", "官方"}
_FALSE_VALUES = {"0", "false", "no", "n", "off", "否", "假", "非官方", ""}


def _missing(value: Any) -> bool:
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return value is None


def _as_text(value: Any, default: str = "") -> str:
    if _missing(value):
        return default
    return str(value).strip()


def _as_bool(value: Any, default: bool = False) -> bool:
    if _missing(value):
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = str(value).strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    return default


def _as_float(value: Any, default: float) -> float:
    if _missing(value):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_datetime(value: Any, default: datetime) -> datetime:
    if _missing(value):
        return default
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return default
    result = parsed.to_pydatetime() if hasattr(parsed, "to_pydatetime") else parsed
    # SQLite stores ISO text; convert timezone-aware values to a naive local timestamp
    # to keep comparisons consistent with other adapters.
    if result.tzinfo is not None:
        result = result.astimezone().replace(tzinfo=None)
    return result


class LocalImportDataSource(DataSource):
    name = "local_import"

    def health_check(self) -> dict[str, object]:
        return {
            "source_name": self.name,
            "status": "正常",
            "latency_ms": 0,
            "last_success_at": datetime.now(),
            "last_error": "",
            "records_today": 0,
            "quality_score": 0.85,
        }

    def import_signals(self, path: Path) -> list[Signal]:
        if not path.exists():
            raise DataSourceError(f"文件不存在：{path}")
        if path.suffix.lower() == ".csv":
            records = pd.read_csv(path).to_dict(orient="records")
        elif path.suffix.lower() in {".json", ".jsonl"}:
            if path.suffix.lower() == ".jsonl":
                records = [
                    json.loads(line)
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
            else:
                value = json.loads(path.read_text(encoding="utf-8"))
                records = value if isinstance(value, list) else value.get("items", [])
        else:
            raise DataSourceError("仅支持 CSV / JSON / JSONL")
        if not isinstance(records, list):
            raise DataSourceError("导入内容必须是记录数组，或包含 items 数组")

        result: list[Signal] = []
        now = datetime.now()
        for row in records:
            if not isinstance(row, dict):
                continue
            title = _as_text(row.get("title") or row.get("标题"))
            if not title:
                continue
            published = _as_datetime(
                row.get("published_at") or row.get("发布时间"), now
            )
            source = _as_text(row.get("source") or row.get("来源"), path.name)
            quality = max(0.0, min(1.0, _as_float(row.get("quality_score"), 0.75)))
            official = _as_bool(row.get("official", row.get("是否官方", False)))
            source_kind_raw = _as_text(row.get("source_kind") or row.get("来源类型"))
            try:
                source_kind = SourceKind(source_kind_raw) if source_kind_raw else (
                    SourceKind.OFFICIAL if official else SourceKind.LOCAL
                )
            except ValueError:
                source_kind = SourceKind.OFFICIAL if official else SourceKind.LOCAL
            evidence = Evidence(
                source_name=source,
                source_kind=source_kind,
                title=title,
                url=_as_text(row.get("url") or row.get("链接")),
                published_at=published,
                official=official,
                independent_group=_as_text(
                    row.get("independent_group") or row.get("独立来源组"), source
                ),
                excerpt=_as_text(row.get("excerpt") or row.get("摘要")),
                quality_score=quality,
                raw=row,
            )
            result.append(
                Signal(
                    title=title,
                    theme=_as_text(row.get("theme") or row.get("主题"), "本地导入"),
                    summary=_as_text(row.get("summary") or row.get("摘要")),
                    symbol=_as_text(row.get("symbol") or row.get("代码")),
                    company=_as_text(row.get("company") or row.get("公司")),
                    captured_at=now,
                    source_count=max(1, int(_as_float(row.get("source_count"), 1))),
                    platform_count=max(1, int(_as_float(row.get("platform_count"), 1))),
                    theme_age_days=max(0, int(_as_float(row.get("theme_age_days"), 0))),
                    heat_score=max(0.0, min(100.0, _as_float(row.get("heat_score"), 0.0))),
                    evidence=[evidence],
                    tags=["本地导入"],
                )
            )
        return result
