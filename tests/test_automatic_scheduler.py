from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from queue import Queue
from threading import Event, Thread
from zoneinfo import ZoneInfo

from app.orchestration.automatic_scheduler import (
    AutomaticScanRunner,
    CallbackSlotRunStore,
    InMemorySlotRunStore,
    ResearchStatus,
    ScanBatch,
    SlotStatus,
    TickStatus,
)


SHANGHAI = ZoneInfo("Asia/Shanghai")
MONDAY = datetime(2026, 8, 31, 8, 35, tzinfo=SHANGHAI)


class MutableClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


def runner_at(
    now: datetime,
    *,
    scan=lambda _context: (),
    research=lambda _candidate_id, _context: None,
    store=None,
    grace_period: timedelta = timedelta(minutes=20),
    max_candidates: int | None = None,
) -> AutomaticScanRunner:
    return AutomaticScanRunner(
        {
            "pre_market": "08:30",
            "intraday": "12:05",
            "post_market": "16:20",
        },
        scan=scan,
        research=research,
        store=store,
        clock=lambda: now,
        grace_period=grace_period,
        max_candidates=max_candidates,
    )


def test_due_slot_executes_scan_then_each_unique_candidate() -> None:
    calls: list[tuple[str, object]] = []

    def scan(context):
        calls.append(("scan", context.slot_name))
        return ScanBatch((11, 12, 11, 13), {"inserted": 3})

    def research(candidate_id, context):
        calls.append(("research", candidate_id))
        return {"candidate_id": candidate_id, "slot": context.slot_name}

    result = runner_at(MONDAY, scan=scan, research=research, max_candidates=2).run_due()

    assert result.status is TickStatus.SUCCEEDED
    assert len(result.slots) == 1
    slot = result.slots[0]
    assert slot.context.run_key == "2026-08-31:pre_market"
    assert slot.context.slot_label == "盘前"
    assert slot.scan == ScanBatch((11, 12), {"inserted": 3})
    assert [item.candidate_id for item in slot.research] == [11, 12]
    assert all(item.status is ResearchStatus.SUCCEEDED for item in slot.research)
    assert calls == [("scan", "pre_market"), ("research", 11), ("research", 12)]


def test_same_trading_date_and_slot_is_idempotent_but_next_day_runs() -> None:
    clock = MutableClock(MONDAY)
    store = InMemorySlotRunStore()
    scans: list[date] = []
    runner = AutomaticScanRunner(
        {"pre_market": "08:30"},
        scan=lambda context: scans.append(context.trading_date) or (),
        research=lambda _candidate_id, _context: None,
        store=store,
        clock=clock,
        grace_period=timedelta(minutes=20),
    )

    first = runner.run_due()
    duplicate = runner.run_due()
    clock.value += timedelta(days=1)
    next_day = runner.run_due()

    assert first.status is TickStatus.SUCCEEDED
    assert duplicate.status is TickStatus.ALREADY_RUN
    assert duplicate.slots[0].status is SlotStatus.ALREADY_RUN
    assert next_day.status is TickStatus.SUCCEEDED
    assert scans == [date(2026, 8, 31), date(2026, 9, 1)]
    assert store.claimed_keys() == frozenset({
        "2026-08-31:pre_market",
        "2026-09-01:pre_market",
    })


def test_persistent_claim_is_shared_across_runner_instances() -> None:
    store = InMemorySlotRunStore()
    calls: list[str] = []
    first = runner_at(MONDAY, scan=lambda context: calls.append(context.run_key) or (), store=store)
    second = runner_at(
        MONDAY,
        scan=lambda context: calls.append(context.run_key) or (),
        store=store,
    )

    assert first.run_due().status is TickStatus.SUCCEEDED
    assert second.run_due().status is TickStatus.ALREADY_RUN
    assert calls == ["2026-08-31:pre_market"]


def test_missed_session_only_runs_inside_finite_grace_window() -> None:
    calls: list[str] = []
    inside = runner_at(
        MONDAY.replace(hour=8, minute=49),
        scan=lambda context: calls.append(context.slot_name) or (),
        grace_period=timedelta(minutes=20),
    ).run_due()
    outside = runner_at(
        MONDAY.replace(hour=8, minute=51),
        scan=lambda context: calls.append(context.slot_name) or (),
        grace_period=timedelta(minutes=20),
    ).run_due()

    assert inside.status is TickStatus.SUCCEEDED
    assert outside.status is TickStatus.IDLE
    assert calls == ["pre_market"]


def test_weekends_do_not_run_and_custom_calendar_is_injectable() -> None:
    saturday = MONDAY.replace(day=29)
    calls: list[str] = []
    default_result = runner_at(
        saturday, scan=lambda context: calls.append(context.slot_name) or ()
    ).run_due()
    override_runner = AutomaticScanRunner(
        {"pre_market": "08:30"},
        scan=lambda context: calls.append(context.slot_name) or (),
        research=lambda _candidate_id, _context: None,
        clock=lambda: saturday,
        is_trading_day=lambda day: day == date(2026, 8, 29),
    )

    assert default_result.status is TickStatus.NOT_TRADING_DAY
    assert override_runner.run_due().status is TickStatus.SUCCEEDED
    assert calls == ["pre_market"]


def test_clock_is_converted_to_configured_timezone() -> None:
    utc_now = datetime(2026, 8, 31, 0, 35, tzinfo=timezone.utc)
    result = runner_at(utc_now).run_due()

    assert result.status is TickStatus.SUCCEEDED
    assert result.observed_at == MONDAY
    assert result.slots[0].context.trading_date == date(2026, 8, 31)


def test_research_failure_is_structured_and_other_candidates_continue() -> None:
    researched: list[int] = []

    def research(candidate_id, _context):
        researched.append(candidate_id)
        if candidate_id == 2:
            raise RuntimeError("provider timeout")
        return "ok"

    result = runner_at(MONDAY, scan=lambda _context: (1, 2, 3), research=research).run_due()

    assert result.status is TickStatus.PARTIAL_FAILURE
    assert result.slots[0].status is SlotStatus.PARTIAL_FAILURE
    assert researched == [1, 2, 3]
    assert result.errors[0].stage == "research"
    assert result.errors[0].code == "RESEARCH_CALLBACK_FAILED"
    assert result.errors[0].candidate_id == 2
    assert result.errors[0].exception_type == "RuntimeError"
    assert result.slots[0].research[1].status is ResearchStatus.FAILED


def test_scan_and_persistence_failures_are_returned_not_silenced() -> None:
    persisted = []
    store = CallbackSlotRunStore(
        claim=lambda _context: True,
        finish=lambda result: persisted.append(result),
    )

    def broken_scan(_context):
        raise ConnectionError("source unavailable")

    result = runner_at(MONDAY, scan=broken_scan, store=store).run_due()
    assert result.status is TickStatus.FAILED
    assert result.errors[0].code == "SCAN_CALLBACK_FAILED"
    assert persisted[0].status is SlotStatus.FAILED

    broken_store = CallbackSlotRunStore(
        claim=lambda _context: (_ for _ in ()).throw(OSError("database locked")),
        finish=lambda _result: None,
    )
    claim_result = runner_at(MONDAY, store=broken_store).run_due()
    assert claim_result.status is TickStatus.FAILED
    assert claim_result.errors[0].code == "SLOT_CLAIM_FAILED"


def test_concurrent_tick_returns_busy_without_duplicate_callbacks() -> None:
    entered = Event()
    release = Event()
    output: Queue = Queue()
    calls: list[str] = []

    def blocking_scan(context):
        calls.append(context.run_key)
        entered.set()
        assert release.wait(timeout=2)
        return ()

    runner = runner_at(MONDAY, scan=blocking_scan)
    worker = Thread(target=lambda: output.put(runner.run_due()), daemon=True)
    worker.start()
    assert entered.wait(timeout=2)

    concurrent = runner.run_due()
    release.set()
    worker.join(timeout=2)
    completed = output.get(timeout=1)

    assert concurrent.status is TickStatus.BUSY
    assert completed.status is TickStatus.SUCCEEDED
    assert calls == ["2026-08-31:pre_market"]


def test_invalid_callback_output_and_naive_clock_are_structured_errors() -> None:
    invalid_scan = runner_at(MONDAY, scan=lambda _context: {"candidate_ids": [1]}).run_due()
    assert invalid_scan.status is TickStatus.FAILED
    assert invalid_scan.errors[0].stage == "scan"
    assert invalid_scan.errors[0].exception_type == "TypeError"

    naive = runner_at(MONDAY.replace(tzinfo=None)).run_due()
    assert naive.status is TickStatus.FAILED
    assert naive.observed_at is None
    assert naive.errors[0].code == "CLOCK_READ_FAILED"
