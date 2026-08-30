from __future__ import annotations

from app.core.config import AppConfig
from app.core.database import Database
from app.data.registry import DataSourceRegistry
from app.llm.registry import LLMRegistry


class HealthService:
    def __init__(self, config: AppConfig, db: Database,
                 data_sources: DataSourceRegistry, llm: LLMRegistry) -> None:
        self.config = config
        self.db = db
        self.data_sources = data_sources
        self.llm = llm

    def refresh_sources(self) -> list[dict[str, object]]:
        rows = self.data_sources.health_rows()
        for row in rows:
            self.db.upsert_source_health(
                source_name=str(row["source_name"]), status=str(row["status"]),
                latency_ms=int(row.get("latency_ms", 0) or 0),
                last_success_at=row.get("last_success_at"),
                last_error=str(row.get("last_error", "")),
                records_today=int(row.get("records_today", 0) or 0),
                quality_score=float(row.get("quality_score", 0) or 0),
            )
        return rows

    def budget_summary(self) -> dict[str, float | str]:
        spent = self.db.month_cost()
        budget = float(self.config.get("budget.monthly_cny", 1500))
        pct = spent / budget * 100 if budget else 0.0
        if pct >= 100:
            status = "已超预算"
        elif pct >= float(self.config.get("budget.alert_at_pct", 75)):
            status = "接近预算"
        else:
            status = "正常"
        return {"spent": round(spent, 4), "budget": budget, "pct": round(pct, 2), "status": status}
