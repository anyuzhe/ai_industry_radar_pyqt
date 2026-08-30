"""Deterministic execution core for the three daily research sessions.

The scheduler deliberately does not know about SQLite, Qt, APScheduler, or the
pipeline implementation.  Hosts inject two business callbacks and a small
persistence adapter.  This keeps the scheduling rules testable and lets a CLI,
desktop timer, or operating-system job all use the same idempotency semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import Enum
from threading import Lock
from typing import Any, Protocol
from zoneinfo import ZoneInfo


class TickStatus(str, Enum):
    SUCCEEDED = "succeeded"
    PARTIAL_FAILURE = "partial_failure"
    FAILED = "failed"
    ALREADY_RUN = "already_run"
    IDLE = "idle"
    NOT_TRADING_DAY = "not_trading_day"
    BUSY = "busy"


class SlotStatus(str, Enum):
    SUCCEEDED = "succeeded"
    PARTIAL_FAILURE = "partial_failure"
    FAILED = "failed"
    ALREADY_RUN = "already_run"


class ResearchStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class SchedulerError:
    """A serializable error returned to the caller instead of being swallowed."""

    stage: str
    code: str
    message: str
    exception_type: str = ""
    slot_name: str = ""
    candidate_id: int | None = None
    retryable: bool = False

    @classmethod
    def from_exception(
        cls,
        *,
        stage: str,
        code: str,
        exception: BaseException,
        slot_name: str = "",
        candidate_id: int | None = None,
        retryable: bool = False,
    ) -> SchedulerError:
        return cls(
            stage=stage,
            code=code,
            message=str(exception) or exception.__class__.__name__,
            exception_type=exception.__class__.__name__,
            slot_name=slot_name,
            candidate_id=candidate_id,
            retryable=retryable,
        )


@dataclass(frozen=True)
class SessionSpec:
    name: str
    label: str
    at: time
    grace_period: timedelta


@dataclass(frozen=True)
class SlotRunContext:
    """Stable identity and timing data passed to every injected callback."""

    run_key: str
    slot_name: str
    slot_label: str
    trading_date: date
    scheduled_at: datetime
    deadline: datetime
    started_at: datetime


@dataclass(frozen=True)
class ScanBatch:
    """Candidate identifiers emitted by a scan, plus optional audit metadata."""

    candidate_ids: tuple[int, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
    errors: tuple[SchedulerError, ...] = ()


@dataclass(frozen=True)
class ResearchExecution:
    candidate_id: int
    status: ResearchStatus
    output: Any = None
    error: SchedulerError | None = None


@dataclass(frozen=True)
class SlotExecutionResult:
    context: SlotRunContext
    status: SlotStatus
    scan: ScanBatch | None
    research: tuple[ResearchExecution, ...]
    errors: tuple[SchedulerError, ...]
    finished_at: datetime


@dataclass(frozen=True)
class SchedulerTickResult:
    status: TickStatus
    observed_at: datetime | None
    slots: tuple[SlotExecutionResult, ...] = ()
    errors: tuple[SchedulerError, ...] = ()


class SlotRunStore(Protocol):
    """Persistence boundary used to provide cross-process idempotency.

    ``try_claim`` must be atomic.  It returns ``True`` only for the first caller
    that claims ``context.run_key``.  Implementations normally enforce a unique
    key in persistent storage.  ``finish`` stores the structured terminal result.
    """

    def try_claim(self, context: SlotRunContext) -> bool:
        ...

    def finish(self, result: SlotExecutionResult) -> None:
        ...


class CallbackSlotRunStore:
    """Small adapter for integrating existing repository/database functions."""

    def __init__(
        self,
        claim: Callable[[SlotRunContext], bool],
        finish: Callable[[SlotExecutionResult], None],
    ) -> None:
        self._claim = claim
        self._finish = finish

    def try_claim(self, context: SlotRunContext) -> bool:
        return bool(self._claim(context))

    def finish(self, result: SlotExecutionResult) -> None:
        self._finish(result)


class InMemorySlotRunStore:
    """Thread-safe store useful for tests and single-process desktop sessions."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._claimed: set[str] = set()
        self._results: dict[str, SlotExecutionResult] = {}

    def try_claim(self, context: SlotRunContext) -> bool:
        with self._lock:
            if context.run_key in self._claimed:
                return False
            self._claimed.add(context.run_key)
            return True

    def finish(self, result: SlotExecutionResult) -> None:
        with self._lock:
            self._results[result.context.run_key] = result

    def result_for(self, run_key: str) -> SlotExecutionResult | None:
        with self._lock:
            return self._results.get(run_key)

    def claimed_keys(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._claimed)


ScanCallback = Callable[[SlotRunContext], ScanBatch | Iterable[int] | None]
ResearchCallback = Callable[[int, SlotRunContext], Any]
TradingDayPredicate = Callable[[date], bool]
Clock = Callable[[], datetime]


class AutomaticScanRunner:
    """Run every due daily session at most once per trading date.

    Calls are intentionally non-blocking with respect to one another: when a
    previous tick is still executing, another call returns ``BUSY`` immediately.
    A persistent ``SlotRunStore`` additionally prevents duplicates across runner
    instances and processes.
    """

    LABELS = {"pre_market": "盘前", "intraday": "盘中", "post_market": "盘后"}

    def __init__(
        self,
        scans: Mapping[str, str | time],
        *,
        scan: ScanCallback,
        research: ResearchCallback,
        store: SlotRunStore | None = None,
        timezone: str = "Asia/Shanghai",
        clock: Clock | None = None,
        is_trading_day: TradingDayPredicate | None = None,
        grace_period: timedelta = timedelta(minutes=30),
        grace_periods: Mapping[str, timedelta] | None = None,
        max_candidates: int | None = None,
    ) -> None:
        if not scans:
            raise ValueError("scans must contain at least one session")
        if grace_period < timedelta(0):
            raise ValueError("grace_period cannot be negative")
        if max_candidates is not None and max_candidates < 0:
            raise ValueError("max_candidates cannot be negative")

        self.timezone = ZoneInfo(timezone)
        self._clock = clock or (lambda: datetime.now(self.timezone))
        self._is_trading_day = is_trading_day or (lambda day: day.weekday() < 5)
        self._scan = scan
        self._research = research
        self._store = store if store is not None else InMemorySlotRunStore()
        self._max_candidates = max_candidates
        self._run_lock = Lock()
        per_slot = dict(grace_periods or {})
        self.sessions = tuple(
            sorted(
                (
                    SessionSpec(
                        name=name,
                        label=self.LABELS.get(name, name),
                        at=self._parse_time(raw_time),
                        grace_period=self._validated_grace(
                            name, per_slot.get(name, grace_period)
                        ),
                    )
                    for name, raw_time in scans.items()
                ),
                key=lambda item: item.at,
            )
        )

    @staticmethod
    def _parse_time(value: str | time) -> time:
        if isinstance(value, time):
            if value.tzinfo is not None:
                raise ValueError("session times must not contain timezone information")
            return value
        try:
            parsed = time.fromisoformat(str(value))
        except ValueError as exc:
            raise ValueError(f"invalid session time: {value!r}") from exc
        if parsed.tzinfo is not None:
            raise ValueError("session times must not contain timezone information")
        return parsed

    @staticmethod
    def _validated_grace(name: str, value: timedelta) -> timedelta:
        if value < timedelta(0):
            raise ValueError(f"grace period cannot be negative for session {name!r}")
        return value

    def run_due(self) -> SchedulerTickResult:
        """Execute every session currently inside its grace window."""

        try:
            observed_at = self._read_clock()
        except Exception as exc:
            error = SchedulerError.from_exception(
                stage="clock",
                code="CLOCK_READ_FAILED",
                exception=exc,
                retryable=True,
            )
            return SchedulerTickResult(TickStatus.FAILED, None, errors=(error,))

        if not self._run_lock.acquire(blocking=False):
            return SchedulerTickResult(TickStatus.BUSY, observed_at)

        try:
            return self._run_due_locked(observed_at)
        finally:
            self._run_lock.release()

    def _run_due_locked(self, observed_at: datetime) -> SchedulerTickResult:
        try:
            trading_day = bool(self._is_trading_day(observed_at.date()))
        except Exception as exc:
            error = SchedulerError.from_exception(
                stage="calendar",
                code="TRADING_CALENDAR_FAILED",
                exception=exc,
                retryable=True,
            )
            return SchedulerTickResult(TickStatus.FAILED, observed_at, errors=(error,))

        if not trading_day:
            return SchedulerTickResult(TickStatus.NOT_TRADING_DAY, observed_at)

        contexts = self._due_contexts(observed_at)
        if not contexts:
            return SchedulerTickResult(TickStatus.IDLE, observed_at)

        results = tuple(self._execute(context) for context in contexts)
        errors = tuple(error for result in results for error in result.errors)
        return SchedulerTickResult(
            status=self._tick_status(results),
            observed_at=observed_at,
            slots=results,
            errors=errors,
        )

    def _due_contexts(self, observed_at: datetime) -> tuple[SlotRunContext, ...]:
        contexts: list[SlotRunContext] = []
        for session in self.sessions:
            scheduled_at = datetime.combine(
                observed_at.date(), session.at, tzinfo=self.timezone
            )
            deadline = scheduled_at + session.grace_period
            if scheduled_at <= observed_at <= deadline:
                contexts.append(SlotRunContext(
                    run_key=f"{observed_at.date().isoformat()}:{session.name}",
                    slot_name=session.name,
                    slot_label=session.label,
                    trading_date=observed_at.date(),
                    scheduled_at=scheduled_at,
                    deadline=deadline,
                    started_at=observed_at,
                ))
        return tuple(contexts)

    def _execute(self, context: SlotRunContext) -> SlotExecutionResult:
        try:
            claimed = self._store.try_claim(context)
        except Exception as exc:
            error = SchedulerError.from_exception(
                stage="persistence",
                code="SLOT_CLAIM_FAILED",
                exception=exc,
                slot_name=context.slot_name,
                retryable=True,
            )
            return SlotExecutionResult(
                context=context,
                status=SlotStatus.FAILED,
                scan=None,
                research=(),
                errors=(error,),
                finished_at=context.started_at,
            )

        if not claimed:
            return SlotExecutionResult(
                context=context,
                status=SlotStatus.ALREADY_RUN,
                scan=None,
                research=(),
                errors=(),
                finished_at=context.started_at,
            )

        errors: list[SchedulerError] = []
        executions: list[ResearchExecution] = []
        batch: ScanBatch | None = None
        try:
            batch = self._normalise_scan_batch(self._scan(context))
        except Exception as exc:
            errors.append(SchedulerError.from_exception(
                stage="scan",
                code="SCAN_CALLBACK_FAILED",
                exception=exc,
                slot_name=context.slot_name,
                retryable=True,
            ))
        else:
            errors.extend(batch.errors)
            for candidate_id in batch.candidate_ids:
                try:
                    output = self._research(candidate_id, context)
                except Exception as exc:
                    error = SchedulerError.from_exception(
                        stage="research",
                        code="RESEARCH_CALLBACK_FAILED",
                        exception=exc,
                        slot_name=context.slot_name,
                        candidate_id=candidate_id,
                        retryable=True,
                    )
                    errors.append(error)
                    executions.append(ResearchExecution(
                        candidate_id=candidate_id,
                        status=ResearchStatus.FAILED,
                        error=error,
                    ))
                else:
                    executions.append(ResearchExecution(
                        candidate_id=candidate_id,
                        status=ResearchStatus.SUCCEEDED,
                        output=output,
                    ))

        finished_at = self._finish_time(context.started_at, errors, context.slot_name)
        result = SlotExecutionResult(
            context=context,
            status=self._slot_status(batch, errors),
            scan=batch,
            research=tuple(executions),
            errors=tuple(errors),
            finished_at=finished_at,
        )
        try:
            self._store.finish(result)
        except Exception as exc:
            error = SchedulerError.from_exception(
                stage="persistence",
                code="SLOT_FINALIZE_FAILED",
                exception=exc,
                slot_name=context.slot_name,
                retryable=True,
            )
            result = replace(
                result,
                status=SlotStatus.FAILED,
                errors=(*result.errors, error),
            )
        return result

    def _normalise_scan_batch(
        self, value: ScanBatch | Iterable[int] | None
    ) -> ScanBatch:
        if value is None:
            return ScanBatch()
        if isinstance(value, ScanBatch):
            raw_ids = value.candidate_ids
            metadata = value.metadata
            batch_errors = value.errors
        else:
            if isinstance(value, (str, bytes, Mapping)):
                raise TypeError("scan callback must return ScanBatch, candidate IDs, or None")
            raw_ids = tuple(value)
            metadata = {}
            batch_errors = ()

        if any(not isinstance(error, SchedulerError) for error in batch_errors):
            raise TypeError("ScanBatch errors must contain SchedulerError values")

        if self._max_candidates == 0:
            return ScanBatch((), metadata, batch_errors)

        candidate_ids: list[int] = []
        seen: set[int] = set()
        for candidate_id in raw_ids:
            if isinstance(candidate_id, bool) or not isinstance(candidate_id, int):
                raise TypeError(f"candidate ID must be int, got {candidate_id!r}")
            if candidate_id <= 0:
                raise ValueError(f"candidate ID must be positive, got {candidate_id}")
            if candidate_id not in seen:
                seen.add(candidate_id)
                candidate_ids.append(candidate_id)
            if self._max_candidates is not None and len(candidate_ids) >= self._max_candidates:
                break
        return ScanBatch(tuple(candidate_ids), metadata, batch_errors)

    def _finish_time(
        self,
        fallback: datetime,
        errors: list[SchedulerError],
        slot_name: str,
    ) -> datetime:
        try:
            return self._read_clock()
        except Exception as exc:
            errors.append(SchedulerError.from_exception(
                stage="clock",
                code="CLOCK_READ_FAILED",
                exception=exc,
                slot_name=slot_name,
                retryable=True,
            ))
            return fallback

    def _read_clock(self) -> datetime:
        value = self._clock()
        if not isinstance(value, datetime):
            raise TypeError("clock must return datetime")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        return value.astimezone(self.timezone)

    @staticmethod
    def _slot_status(
        batch: ScanBatch | None, errors: list[SchedulerError]
    ) -> SlotStatus:
        if batch is None:
            return SlotStatus.FAILED
        return SlotStatus.PARTIAL_FAILURE if errors else SlotStatus.SUCCEEDED

    @staticmethod
    def _tick_status(results: tuple[SlotExecutionResult, ...]) -> TickStatus:
        statuses = {result.status for result in results}
        if statuses == {SlotStatus.ALREADY_RUN}:
            return TickStatus.ALREADY_RUN
        failures = statuses & {SlotStatus.FAILED, SlotStatus.PARTIAL_FAILURE}
        successes = statuses & {SlotStatus.SUCCEEDED, SlotStatus.ALREADY_RUN}
        if failures and successes:
            return TickStatus.PARTIAL_FAILURE
        if failures:
            return (
                TickStatus.FAILED
                if statuses == {SlotStatus.FAILED}
                else TickStatus.PARTIAL_FAILURE
            )
        return TickStatus.SUCCEEDED
