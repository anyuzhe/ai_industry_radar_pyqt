from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import AppConfig


@dataclass(frozen=True)
class ScanSlot:
    name: str
    label: str
    scheduled_at: datetime


class ScanPlanner:
    LABELS = {"pre_market": "盘前", "intraday": "盘中", "post_market": "盘后"}

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.timezone = ZoneInfo(str(config.get("pipeline.timezone", "Asia/Shanghai")))

    def next_slots(self, now: datetime | None = None) -> list[ScanSlot]:
        now = now.astimezone(self.timezone) if now else datetime.now(self.timezone)
        scans = self.config.get("pipeline.scans", {})
        result: list[ScanSlot] = []
        for key, value in scans.items():
            hour, minute = (int(part) for part in str(value).split(":"))
            candidate = datetime.combine(now.date(), time(hour, minute), tzinfo=self.timezone)
            if candidate <= now:
                candidate += timedelta(days=1)
            while candidate.weekday() >= 5:
                candidate += timedelta(days=1)
            result.append(ScanSlot(key, self.LABELS.get(key, key), candidate))
        return sorted(result, key=lambda item: item.scheduled_at)
