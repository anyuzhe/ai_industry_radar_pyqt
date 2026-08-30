"""Application adapter for persistent pre/intra/post-market automatic scans."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from threading import Event
from typing import Any

from app.core.config import AppConfig
from app.core.database import Database
from app.orchestration.automatic_scheduler import (
    AutomaticScanRunner,
    ScanBatch,
    SchedulerError,
    SchedulerTickResult,
    SlotExecutionResult,
    SlotRunContext,
    SlotRunStore,
    SlotStatus,
)
from app.orchestration.pipeline import PipelineEngine
from app.services.performance_service import PerformanceLearningService
from app.services.portfolio_service import PortfolioService
from app.services.signal_service import SignalService


def to_jsonable(value: Any) -> Any:
    """Recursively convert scheduler/service values into JSON-safe primitives."""

    if isinstance(value, Enum):
        return to_jsonable(value.value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: to_jsonable(getattr(value, item.name))
            for item in fields(value)
        }
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return to_jsonable(model_dump(mode="json"))
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(item) for item in value]
    return str(value)


class DatabaseSlotRunStore(SlotRunStore):
    """Persist scheduler claims and terminal results in ``scheduled_scan_runs``."""

    STATUS_LABELS = {
        SlotStatus.SUCCEEDED: "完成",
        SlotStatus.PARTIAL_FAILURE: "部分失败",
        SlotStatus.FAILED: "失败",
        SlotStatus.ALREADY_RUN: "已运行",
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    def try_claim(self, context: SlotRunContext) -> bool:
        return self.db.claim_scheduled_scan(
            run_date=context.trading_date.isoformat(),
            slot_name=context.slot_name,
            scheduled_at=context.scheduled_at,
            started_at=context.started_at,
        )

    def finish(self, result: SlotExecutionResult) -> None:
        payload = to_jsonable(result)
        messages = [
            f"{error.code}: {error.message}"
            for error in result.errors
        ]
        self.db.complete_scheduled_scan(
            run_date=result.context.trading_date.isoformat(),
            slot_name=result.context.slot_name,
            status=self.STATUS_LABELS[result.status],
            result=payload,
            error="；".join(messages),
            ended_at=result.finished_at,
        )


class AutomaticScanService:
    """Bind the scheduling core to ingestion, research, and learning services."""

    def __init__(
        self,
        config: AppConfig,
        db: Database,
        signals: SignalService,
        pipeline: PipelineEngine,
        portfolio: PortfolioService,
        performance: PerformanceLearningService,
        *,
        clock: Callable[[], datetime] | None = None,
        is_trading_day: Callable[[date], bool] | None = None,
        grace_period: timedelta | None = None,
        since_hours: int = 48,
        max_candidates: int | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.signals = signals
        self.pipeline = pipeline
        self.portfolio = portfolio
        self.performance = performance
        self.since_hours = max(1, int(since_hours))
        self.store = DatabaseSlotRunStore(db)
        self._cancel = Event()

        scans = config.get("pipeline.scans", {})
        if not isinstance(scans, Mapping):
            raise ValueError("pipeline.scans must be a mapping")
        if grace_period is None:
            grace_minutes = int(config.get("pipeline.scan_grace_minutes", 30))
            grace_period = timedelta(minutes=grace_minutes)
        if max_candidates is None:
            max_candidates = int(config.get("pipeline.max_deep_research_per_scan", 5))
        self.runner = AutomaticScanRunner(
            scans,
            scan=self._scan,
            research=self._research,
            store=self.store,
            timezone=str(config.get("pipeline.timezone", "Asia/Shanghai")),
            clock=clock,
            is_trading_day=is_trading_day,
            grace_period=grace_period,
            max_candidates=max_candidates,
        )

    def run_due(self) -> SchedulerTickResult:
        self._cancel.clear()
        return self.runner.run_due()

    def cancel(self) -> None:
        self._cancel.set()
        self.pipeline.cancel()

    def _scan(self, context: SlotRunContext) -> ScanBatch:
        errors: list[SchedulerError] = []
        if self.config.demo_mode:
            ingestion = self._demo_rescreen(context, errors)
            mode = "demo_rescreen"
        else:
            ingestion = self._live_ingest(context, errors)
            mode = "live_ingest"

        candidates = self.db.list_candidates()
        all_candidate_ids = tuple(int(row["id"]) for row in candidates)
        available_research_candidate_ids = tuple(
            int(row["id"])
            for row in candidates
            if str(row.get("status") or "").startswith("产业埋伏池")
        )
        research_suppressed_reason = ""
        if not self.config.demo_mode:
            source_errors = ingestion.get("errors", {})
            source_counts = ingestion.get("source_counts", {})
            fetched_records = (
                sum(int(value) for value in source_counts.values())
                if isinstance(source_counts, Mapping) else 0
            )
            if ingestion.get("error"):
                research_suppressed_reason = "真实数据采集异常"
            elif isinstance(source_errors, Mapping) and source_errors:
                research_suppressed_reason = "至少一个真实数据源失败"
            elif int(ingestion.get("enabled_sources", 0)) == 0:
                research_suppressed_reason = "没有启用真实网络数据源"
            elif fetched_records == 0:
                research_suppressed_reason = "本轮没有返回真实记录"
        research_candidate_ids = (
            () if research_suppressed_reason else available_research_candidate_ids
        )
        shadow = self._sync_shadow(all_candidate_ids, context, errors)
        performance = self._capture_performance(context, errors)
        return ScanBatch(
            candidate_ids=research_candidate_ids,
            metadata={
                "mode": mode,
                "network_fetch": not self.config.demo_mode,
                "ingestion": ingestion,
                "candidate_count": len(all_candidate_ids),
                "research_candidate_count": len(research_candidate_ids),
                "available_research_candidate_count": len(
                    available_research_candidate_ids
                ),
                "research_suppressed_reason": research_suppressed_reason,
                "shadow_sync": shadow,
                "performance": performance,
            },
            errors=tuple(errors),
        )

    def _demo_rescreen(
        self, context: SlotRunContext, errors: list[SchedulerError]
    ) -> dict[str, Any]:
        try:
            candidate_ids = self.signals.screen_all()
        except Exception as exc:
            errors.append(self._error(
                context, "ingestion", "DEMO_RESCREEN_FAILED", exc
            ))
            return {"rescored": 0, "error": str(exc)}
        return {
            "rescored": len(candidate_ids),
            "network_fetch": False,
        }

    def _live_ingest(
        self, context: SlotRunContext, errors: list[SchedulerError]
    ) -> dict[str, Any]:
        try:
            raw = self.signals.ingest_enabled_sources(since_hours=self.since_hours)
            result = dict(raw)
        except Exception as exc:
            errors.append(self._error(
                context, "ingestion", "LIVE_INGEST_FAILED", exc
            ))
            return {"error": str(exc)}

        enabled_sources = int(result.get("enabled_sources", 0))
        if enabled_sources == 0:
            errors.append(SchedulerError(
                stage="ingestion",
                code="NO_ENABLED_DATA_SOURCE",
                message="非 DEMO 模式没有启用可扫描的网络数据源",
                slot_name=context.slot_name,
                retryable=False,
            ))
        source_errors = result.get("errors", {})
        if isinstance(source_errors, Mapping):
            for source_name, message in source_errors.items():
                errors.append(SchedulerError(
                    stage="ingestion",
                    code="SOURCE_INGEST_FAILED",
                    message=f"{source_name}: {message}",
                    slot_name=context.slot_name,
                    retryable=True,
                ))
        return result

    def _sync_shadow(
        self,
        candidate_ids: tuple[int, ...],
        context: SlotRunContext,
        errors: list[SchedulerError],
    ) -> dict[str, Any]:
        try:
            raw = self.portfolio.sync_shadow_candidates(list(candidate_ids))
            result = dict(raw)
        except Exception as exc:
            errors.append(self._error(
                context, "shadow_sync", "SHADOW_SYNC_FAILED", exc
            ))
            return {"error": str(exc)}
        component_errors = result.get("errors", {})
        if isinstance(component_errors, Mapping):
            for symbol, message in component_errors.items():
                errors.append(SchedulerError(
                    stage="shadow_sync",
                    code="SHADOW_POSITION_FAILED",
                    message=f"{symbol}: {message}",
                    slot_name=context.slot_name,
                    retryable=True,
                ))
        return result

    def _capture_performance(
        self, context: SlotRunContext, errors: list[SchedulerError]
    ) -> dict[str, Any]:
        try:
            raw = self.performance.capture(now=context.started_at)
            result = dict(raw)
        except Exception as exc:
            errors.append(self._error(
                context, "performance", "PERFORMANCE_CAPTURE_FAILED", exc
            ))
            return {"error": str(exc)}
        component_errors = result.get("errors", {})
        if isinstance(component_errors, Mapping):
            for position, message in component_errors.items():
                errors.append(SchedulerError(
                    stage="performance",
                    code="POSITION_PERFORMANCE_FAILED",
                    message=f"{position}: {message}",
                    slot_name=context.slot_name,
                    retryable=True,
                ))
        return result

    def _research(self, candidate_id: int, _context: SlotRunContext) -> dict[str, Any]:
        if self._cancel.is_set():
            raise RuntimeError("自动扫描已取消")
        report = self.pipeline.run(candidate_id=candidate_id)
        return {
            "candidate_id": candidate_id,
            "pipeline_run_id": report.pipeline_run_id,
            "report_id": report.id,
            "symbol": report.symbol,
            "decision": str(report.decision),
            "confidence": report.confidence,
            "created_at": report.created_at.isoformat(),
        }

    @staticmethod
    def _error(
        context: SlotRunContext,
        stage: str,
        code: str,
        exception: BaseException,
    ) -> SchedulerError:
        return SchedulerError.from_exception(
            stage=stage,
            code=code,
            exception=exception,
            slot_name=context.slot_name,
            retryable=True,
        )
