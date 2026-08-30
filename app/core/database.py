from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.domain.models import (
    AgentRun,
    BacktestResult,
    Candidate,
    ConfirmationItem,
    Evidence,
    LearningEvent,
    Position,
    ResearchReport,
    Signal,
)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    theme TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    symbol TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    captured_at TEXT NOT NULL,
    status TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0,
    platform_count INTEGER NOT NULL DEFAULT 0,
    theme_age_days INTEGER NOT NULL DEFAULT 0,
    heat_score REAL NOT NULL DEFAULT 0,
    crowding_score REAL NOT NULL DEFAULT 0,
    independence_score REAL NOT NULL DEFAULT 0,
    tags_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_signals_status ON signals(status);
CREATE INDEX IF NOT EXISTS ix_signals_theme ON signals(theme);
CREATE INDEX IF NOT EXISTS ix_signals_captured_at ON signals(captured_at);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    official INTEGER NOT NULL DEFAULT 0,
    independent_group TEXT NOT NULL DEFAULT '',
    excerpt TEXT NOT NULL DEFAULT '',
    quality_score REAL NOT NULL DEFAULT 0.7,
    raw_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(signal_id) REFERENCES signals(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_evidence_signal ON evidence(signal_id);
CREATE INDEX IF NOT EXISTS ix_evidence_group ON evidence(independent_group);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id INTEGER,
    symbol TEXT NOT NULL,
    company TEXT NOT NULL,
    industry TEXT NOT NULL,
    thesis TEXT NOT NULL,
    confirmation_date TEXT NOT NULL,
    confirmation_type TEXT NOT NULL,
    price_percentile_120d REAL NOT NULL,
    theme_heat REAL NOT NULL,
    financial_inflection_score REAL NOT NULL,
    industry_chain_score REAL NOT NULL,
    evidence_quality_score REAL NOT NULL,
    crowding_score REAL NOT NULL,
    gates_json TEXT NOT NULL DEFAULT '[]',
    total_score REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT '待评估',
    created_at TEXT NOT NULL,
    UNIQUE(signal_id, symbol)
);
CREATE INDEX IF NOT EXISTS ix_candidates_status ON candidates(status);
CREATE INDEX IF NOT EXISTS ix_candidates_confirmation ON candidates(confirmation_date);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id TEXT PRIMARY KEY,
    signal_id INTEGER,
    candidate_id INTEGER,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    decision TEXT NOT NULL DEFAULT '',
    total_cost_cny REAL NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_run_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    layer TEXT NOT NULL,
    status TEXT NOT NULL,
    route TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    started_at TEXT,
    ended_at TEXT,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_cny REAL NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    output_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    UNIQUE(pipeline_run_id, agent_id)
);
CREATE INDEX IF NOT EXISTS ix_agent_runs_pipeline ON agent_runs(pipeline_run_id);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_run_id TEXT NOT NULL UNIQUE,
    candidate_id INTEGER,
    symbol TEXT NOT NULL,
    title TEXT NOT NULL,
    thesis TEXT NOT NULL,
    evidence_summary TEXT NOT NULL,
    bull_case_json TEXT NOT NULL DEFAULT '[]',
    bear_case_json TEXT NOT NULL DEFAULT '[]',
    falsifiers_json TEXT NOT NULL DEFAULT '[]',
    confirmation_date TEXT,
    decision TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0,
    entry_low REAL,
    entry_high REAL,
    stop_price REAL,
    target_price REAL,
    position_pct REAL NOT NULL DEFAULT 0,
    risk_reward_ratio REAL NOT NULL DEFAULT 0,
    final_review TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    content_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_reports_symbol ON reports(symbol);
CREATE INDEX IF NOT EXISTS ix_reports_decision ON reports(decision);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book TEXT NOT NULL,
    symbol TEXT NOT NULL,
    company TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    current_price REAL NOT NULL,
    stop_price REAL,
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    thesis TEXT NOT NULL DEFAULT '',
    source_decision_id INTEGER,
    source_candidate_id INTEGER,
    theme TEXT NOT NULL DEFAULT '',
    weight_key TEXT NOT NULL DEFAULT '',
    benchmark_symbol TEXT NOT NULL DEFAULT '000300.SH',
    entry_benchmark_price REAL
);
CREATE INDEX IF NOT EXISTS ix_positions_book ON positions(book, closed_at);

CREATE TABLE IF NOT EXISTS position_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    position_id INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    price REAL NOT NULL,
    benchmark_price REAL NOT NULL,
    return_pct REAL NOT NULL,
    benchmark_return_pct REAL NOT NULL,
    excess_return_pct REAL NOT NULL,
    drawdown_pct REAL NOT NULL,
    FOREIGN KEY(position_id) REFERENCES positions(id) ON DELETE CASCADE,
    UNIQUE(position_id, captured_at)
);
CREATE INDEX IF NOT EXISTS ix_position_snapshots_position
    ON position_snapshots(position_id, captured_at);

CREATE TABLE IF NOT EXISTS performance_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    position_id INTEGER NOT NULL,
    window_days INTEGER NOT NULL,
    evaluated_at TEXT NOT NULL,
    learning_event_id INTEGER,
    FOREIGN KEY(position_id) REFERENCES positions(id) ON DELETE CASCADE,
    UNIQUE(position_id, window_days)
);

CREATE TABLE IF NOT EXISTS learning_weight_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version INTEGER NOT NULL UNIQUE,
    status TEXT NOT NULL,
    weights_json TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    sample_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    activated_at TEXT
);

CREATE TABLE IF NOT EXISTS confirmations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER,
    symbol TEXT NOT NULL,
    title TEXT NOT NULL,
    due_date TEXT NOT NULL,
    evidence_required TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待验证',
    result TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_confirmations_due ON confirmations(due_date, status);

CREATE TABLE IF NOT EXISTS learning_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    symbol TEXT NOT NULL,
    theme TEXT NOT NULL,
    observed_return_pct REAL NOT NULL,
    benchmark_return_pct REAL NOT NULL,
    weight_key TEXT NOT NULL,
    weight_delta REAL NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_health (
    source_name TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    last_success_at TEXT,
    last_error TEXT NOT NULL DEFAULT '',
    records_today INTEGER NOT NULL DEFAULT 0,
    quality_score REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS budget_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    category TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    pipeline_run_id TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_cny REAL NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_budget_occurred ON budget_ledger(occurred_at);

CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    result_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scheduled_scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date TEXT NOT NULL,
    slot_name TEXT NOT NULL,
    scheduled_at TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    UNIQUE(run_date, slot_name)
);
CREATE INDEX IF NOT EXISTS ix_scheduled_scan_runs_started
    ON scheduled_scan_runs(started_at DESC);
"""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _dt(value: datetime | date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class Database:
    """Thread-safe SQLite gateway. Each transaction owns its own connection."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=30000")
        if os.name != "nt":
            for path in (self.path, Path(f"{self.path}-wal"), Path(f"{self.path}-shm")):
                if path.exists():
                    try:
                        path.chmod(0o600)
                    except OSError:
                        pass
        return conn

    def initialize(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate_schema(conn)
            conn.execute(
                "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('version', '2')"
            )

    @staticmethod
    def _migrate_schema(conn: sqlite3.Connection) -> None:
        """Apply additive migrations for databases created by earlier releases."""
        position_columns = {
            str(row["name"]) for row in conn.execute("PRAGMA table_info(positions)").fetchall()
        }
        additions = {
            "source_candidate_id": "INTEGER",
            "theme": "TEXT NOT NULL DEFAULT ''",
            "weight_key": "TEXT NOT NULL DEFAULT ''",
            "benchmark_symbol": "TEXT NOT NULL DEFAULT '000300.SH'",
            "entry_benchmark_price": "REAL",
        }
        for name, declaration in additions.items():
            if name not in position_columns:
                conn.execute(f"ALTER TABLE positions ADD COLUMN {name} {declaration}")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_positions_candidate "
            "ON positions(source_candidate_id, book)"
        )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return int(cur.lastrowid or 0)

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def table_count(self, table: str) -> int:
        if table not in {
            "signals", "evidence", "candidates", "pipeline_runs", "agent_runs", "reports",
            "positions", "position_snapshots", "performance_reviews", "learning_weight_versions",
            "scheduled_scan_runs", "confirmations", "learning_events", "budget_ledger",
            "backtest_runs"
        }:
            raise ValueError("unsupported table")
        row = self.fetch_one(f"SELECT COUNT(*) AS n FROM {table}")
        return int(row["n"]) if row else 0

    # ---- Signals and evidence -------------------------------------------------
    def insert_signal(self, signal: Signal) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO signals(
                    title, theme, summary, symbol, company, captured_at, status,
                    source_count, platform_count, theme_age_days, heat_score,
                    crowding_score, independence_score, tags_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    signal.title, signal.theme, signal.summary, signal.symbol, signal.company,
                    _dt(signal.captured_at), str(signal.status), signal.source_count,
                    signal.platform_count, signal.theme_age_days, signal.heat_score,
                    signal.crowding_score, signal.independence_score, _json(signal.tags),
                ),
            )
            signal_id = int(cur.lastrowid)
            for evidence in signal.evidence:
                self._insert_evidence_conn(conn, signal_id, evidence)
            return signal_id

    @staticmethod
    def _insert_evidence_conn(conn: sqlite3.Connection, signal_id: int, evidence: Evidence) -> int:
        cur = conn.execute(
            """
            INSERT INTO evidence(
                signal_id, source_name, source_kind, title, url, published_at, captured_at,
                official, independent_group, excerpt, quality_score, raw_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                signal_id, evidence.source_name, str(evidence.source_kind), evidence.title,
                evidence.url, _dt(evidence.published_at), _dt(evidence.captured_at),
                int(evidence.official), evidence.independent_group, evidence.excerpt,
                evidence.quality_score, _json(evidence.raw),
            ),
        )
        return int(cur.lastrowid)

    def add_evidence(self, signal_id: int, evidence: Evidence) -> int:
        with self.transaction() as conn:
            evidence_id = self._insert_evidence_conn(conn, signal_id, evidence)
            self._refresh_signal_source_counts_conn(conn, signal_id)
            return evidence_id

    def merge_signal(self, signal_id: int, incoming: Signal) -> dict[str, int]:
        """Merge new evidence and aggregate fields into an existing signal atomically."""
        inserted = 0
        skipped = 0
        with self.transaction() as conn:
            existing = conn.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
            if not existing:
                raise ValueError(f"信号不存在：{signal_id}")
            rows = conn.execute(
                "SELECT url, source_name, title, published_at FROM evidence WHERE signal_id=?",
                (signal_id,),
            ).fetchall()
            urls = {str(row["url"]).strip() for row in rows if str(row["url"]).strip()}
            fallback_keys = {
                (
                    str(row["source_name"]).strip().casefold(),
                    str(row["title"]).strip().casefold(),
                    str(row["published_at"])[:10],
                )
                for row in rows
            }
            for evidence in incoming.evidence:
                url = evidence.url.strip()
                fallback = (
                    evidence.source_name.strip().casefold(),
                    evidence.title.strip().casefold(),
                    evidence.published_at.date().isoformat(),
                )
                if (url and url in urls) or fallback in fallback_keys:
                    skipped += 1
                    continue
                self._insert_evidence_conn(conn, signal_id, evidence)
                inserted += 1
                if url:
                    urls.add(url)
                fallback_keys.add(fallback)

            evidence_dates = [
                datetime.fromisoformat(str(row[0])).date()
                for row in conn.execute(
                    "SELECT published_at FROM evidence WHERE signal_id=?", (signal_id,)
                ).fetchall()
            ]
            reference_date = incoming.captured_at.date()
            observed_age = (
                max(0, (reference_date - min(evidence_dates)).days) if evidence_dates else 0
            )
            tags = list(dict.fromkeys([
                *json.loads(existing["tags_json"] or "[]"), *incoming.tags,
            ]))
            current_summary = str(existing["summary"] or "")
            merged_summary = (
                incoming.summary if len(incoming.summary) > len(current_summary) else current_summary
            )
            conn.execute(
                """
                UPDATE signals SET
                    title=?, summary=?, symbol=?, company=?, captured_at=?,
                    theme_age_days=?, heat_score=?, tags_json=?
                WHERE id=?
                """,
                (
                    incoming.title or existing["title"], merged_summary,
                    incoming.symbol or existing["symbol"], incoming.company or existing["company"],
                    _dt(max(
                        _naive_utc(datetime.fromisoformat(str(existing["captured_at"]))),
                        _naive_utc(incoming.captured_at),
                    )),
                    max(int(existing["theme_age_days"]), incoming.theme_age_days, observed_age),
                    incoming.heat_score, _json(tags), signal_id,
                ),
            )
            self._refresh_signal_source_counts_conn(conn, signal_id)
        return {"inserted_evidence": inserted, "skipped_evidence": skipped}

    @staticmethod
    def _refresh_signal_source_counts_conn(conn: sqlite3.Connection, signal_id: int) -> None:
        row = conn.execute(
            """
            SELECT COUNT(*) AS source_count,
                   COUNT(DISTINCT CASE WHEN independent_group='' THEN source_name ELSE independent_group END)
                     AS independent_count,
                   COUNT(DISTINCT source_name) AS platform_count
            FROM evidence WHERE signal_id=?
            """, (signal_id,)
        ).fetchone()
        conn.execute(
            "UPDATE signals SET source_count=?, platform_count=?, independence_score=? WHERE id=?",
            (
                int(row["source_count"]), int(row["platform_count"]),
                min(100.0, float(row["independent_count"]) * 25.0), signal_id,
            ),
        )

    def update_signal_scores(self, signal_id: int, crowding: float, independence: float,
                             heat: float, status: str | None = None) -> None:
        if status:
            self.execute(
                "UPDATE signals SET crowding_score=?, independence_score=?, heat_score=?, status=? WHERE id=?",
                (crowding, independence, heat, status, signal_id),
            )
        else:
            self.execute(
                "UPDATE signals SET crowding_score=?, independence_score=?, heat_score=? WHERE id=?",
                (crowding, independence, heat, signal_id),
            )

    def list_signals(self, limit: int = 500) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM signals ORDER BY captured_at DESC, id DESC LIMIT ?", (limit,)
        )

    def get_signal(self, signal_id: int) -> Signal | None:
        row = self.fetch_one("SELECT * FROM signals WHERE id=?", (signal_id,))
        if not row:
            return None
        evidence_rows = self.fetch_all(
            "SELECT * FROM evidence WHERE signal_id=? ORDER BY published_at DESC", (signal_id,)
        )
        evidence = [self._row_to_evidence(item) for item in evidence_rows]
        return Signal(
            id=row["id"], title=row["title"], theme=row["theme"], summary=row["summary"],
            symbol=row["symbol"], company=row["company"], captured_at=row["captured_at"],
            status=row["status"], source_count=row["source_count"],
            platform_count=row["platform_count"], theme_age_days=row["theme_age_days"],
            heat_score=row["heat_score"], crowding_score=row["crowding_score"],
            independence_score=row["independence_score"],
            tags=json.loads(row["tags_json"] or "[]"), evidence=evidence,
        )

    @staticmethod
    def _row_to_evidence(row: dict[str, Any]) -> Evidence:
        return Evidence(
            id=row["id"], signal_id=row["signal_id"], source_name=row["source_name"],
            source_kind=row["source_kind"], title=row["title"], url=row["url"],
            published_at=row["published_at"], captured_at=row["captured_at"],
            official=bool(row["official"]), independent_group=row["independent_group"],
            excerpt=row["excerpt"], quality_score=row["quality_score"],
            raw=json.loads(row["raw_json"] or "{}"),
        )

    # ---- Candidate pool -------------------------------------------------------
    def upsert_candidate(self, candidate: Candidate) -> int:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO candidates(
                    signal_id, symbol, company, industry, thesis, confirmation_date,
                    confirmation_type, price_percentile_120d, theme_heat,
                    financial_inflection_score, industry_chain_score, evidence_quality_score,
                    crowding_score, gates_json, total_score, status, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(signal_id, symbol) DO UPDATE SET
                    company=excluded.company, industry=excluded.industry,
                    thesis=excluded.thesis, confirmation_date=excluded.confirmation_date,
                    confirmation_type=excluded.confirmation_type,
                    price_percentile_120d=excluded.price_percentile_120d,
                    theme_heat=excluded.theme_heat,
                    financial_inflection_score=excluded.financial_inflection_score,
                    industry_chain_score=excluded.industry_chain_score,
                    evidence_quality_score=excluded.evidence_quality_score,
                    crowding_score=excluded.crowding_score,
                    gates_json=excluded.gates_json, total_score=excluded.total_score,
                    status=excluded.status
                """,
                (
                    candidate.signal_id, candidate.symbol, candidate.company, candidate.industry,
                    candidate.thesis, _dt(candidate.confirmation_date), candidate.confirmation_type,
                    candidate.price_percentile_120d, candidate.theme_heat,
                    candidate.financial_inflection_score, candidate.industry_chain_score,
                    candidate.evidence_quality_score, candidate.crowding_score,
                    _json([gate.model_dump() for gate in candidate.gates]), candidate.total_score,
                    candidate.status, _dt(candidate.created_at),
                ),
            )
            row = conn.execute(
                "SELECT id FROM candidates WHERE signal_id IS ? AND symbol=?",
                (candidate.signal_id, candidate.symbol),
            ).fetchone()
            return int(row["id"])

    def list_candidates(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            "SELECT * FROM candidates ORDER BY total_score DESC, confirmation_date ASC LIMIT ?",
            (limit,),
        )
        for row in rows:
            row["gates"] = json.loads(row.pop("gates_json") or "[]")
        return rows

    def get_candidate(self, candidate_id: int) -> Candidate | None:
        row = self.fetch_one("SELECT * FROM candidates WHERE id=?", (candidate_id,))
        if not row:
            return None
        row["gates"] = json.loads(row.pop("gates_json") or "[]")
        return Candidate(**row)

    # ---- Pipeline -------------------------------------------------------------
    def create_pipeline_run(self, run_id: str, signal_id: int | None,
                            candidate_id: int | None) -> None:
        self.execute(
            "INSERT INTO pipeline_runs(id, signal_id, candidate_id, status, started_at) VALUES(?,?,?,?,?)",
            (run_id, signal_id, candidate_id, "运行中", _dt(datetime.now())),
        )

    def complete_pipeline_run(self, run_id: str, status: str, decision: str,
                              total_cost_cny: float, error: str = "") -> None:
        self.execute(
            """
            UPDATE pipeline_runs SET status=?, decision=?, total_cost_cny=?, ended_at=?, error=?
            WHERE id=?
            """,
            (status, decision, total_cost_cny, _dt(datetime.now()), error, run_id),
        )

    def save_agent_run(self, run: AgentRun) -> int:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs(
                    pipeline_run_id, agent_id, agent_name, layer, status, route, provider, model,
                    started_at, ended_at, latency_ms, input_tokens, output_tokens, cost_cny,
                    summary, output_json, error
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(pipeline_run_id, agent_id) DO UPDATE SET
                    status=excluded.status, provider=excluded.provider, model=excluded.model,
                    started_at=excluded.started_at, ended_at=excluded.ended_at,
                    latency_ms=excluded.latency_ms, input_tokens=excluded.input_tokens,
                    output_tokens=excluded.output_tokens, cost_cny=excluded.cost_cny,
                    summary=excluded.summary, output_json=excluded.output_json,
                    error=excluded.error
                """,
                (
                    run.pipeline_run_id, run.agent_id, run.agent_name, run.layer, str(run.status),
                    run.route, run.provider, run.model, _dt(run.started_at), _dt(run.ended_at),
                    run.latency_ms, run.input_tokens, run.output_tokens, run.cost_cny,
                    run.summary, _json(run.output), run.error,
                ),
            )
            row = conn.execute(
                "SELECT id FROM agent_runs WHERE pipeline_run_id=? AND agent_id=?",
                (run.pipeline_run_id, run.agent_id),
            ).fetchone()
            return int(row["id"])

    def list_agent_runs(self, pipeline_run_id: str) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            "SELECT * FROM agent_runs WHERE pipeline_run_id=? ORDER BY id", (pipeline_run_id,)
        )
        for row in rows:
            row["output"] = json.loads(row.pop("output_json") or "{}")
        return rows

    def latest_pipeline_run(self) -> dict[str, Any] | None:
        return self.fetch_one("SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT 1")

    # ---- Reports --------------------------------------------------------------
    def save_report(self, report: ResearchReport) -> int:
        with self.transaction() as conn:
            return self._save_report_conn(conn, report)

    def save_report_and_complete_run(
        self,
        report: ResearchReport,
        total_cost_cny: float,
    ) -> int:
        """Persist the final report and mark its pipeline run complete atomically."""
        with self.transaction() as conn:
            report_id = self._save_report_conn(conn, report)
            cursor = conn.execute(
                """
                UPDATE pipeline_runs
                SET status=?, decision=?, total_cost_cny=?, ended_at=?, error=?
                WHERE id=?
                """,
                (
                    "完成",
                    str(report.decision),
                    total_cost_cny,
                    _dt(datetime.now()),
                    "",
                    report.pipeline_run_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"流水线运行不存在：{report.pipeline_run_id}")
            return report_id

    @staticmethod
    def _save_report_conn(conn: sqlite3.Connection, report: ResearchReport) -> int:
        conn.execute(
            """
            INSERT INTO reports(
                pipeline_run_id, candidate_id, symbol, title, thesis, evidence_summary,
                bull_case_json, bear_case_json, falsifiers_json, confirmation_date,
                decision, confidence, entry_low, entry_high, stop_price, target_price,
                position_pct, risk_reward_ratio, final_review, created_at, content_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(pipeline_run_id) DO UPDATE SET
                candidate_id=excluded.candidate_id, symbol=excluded.symbol, title=excluded.title,
                thesis=excluded.thesis, evidence_summary=excluded.evidence_summary,
                bull_case_json=excluded.bull_case_json, bear_case_json=excluded.bear_case_json,
                falsifiers_json=excluded.falsifiers_json,
                confirmation_date=excluded.confirmation_date, decision=excluded.decision,
                confidence=excluded.confidence, entry_low=excluded.entry_low,
                entry_high=excluded.entry_high, stop_price=excluded.stop_price,
                target_price=excluded.target_price, position_pct=excluded.position_pct,
                risk_reward_ratio=excluded.risk_reward_ratio, final_review=excluded.final_review,
                content_json=excluded.content_json
            """,
            (
                report.pipeline_run_id, report.candidate_id, report.symbol, report.title,
                report.thesis, report.evidence_summary, _json(report.bull_case),
                _json(report.bear_case), _json(report.falsifiers), _dt(report.confirmation_date),
                str(report.decision), report.confidence, report.entry_low, report.entry_high,
                report.stop_price, report.target_price, report.position_pct,
                report.risk_reward_ratio, report.final_review, _dt(report.created_at),
                _json(report.content),
            ),
        )
        row = conn.execute(
            "SELECT id FROM reports WHERE pipeline_run_id=?", (report.pipeline_run_id,)
        ).fetchone()
        if row is None:
            raise RuntimeError("报告保存后未能读取主键")
        return int(row["id"])

    def list_reports(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM reports ORDER BY created_at DESC LIMIT ?", (limit,)
        )

    def get_report(self, report_id: int) -> ResearchReport | None:
        row = self.fetch_one("SELECT * FROM reports WHERE id=?", (report_id,))
        if not row:
            return None
        return ResearchReport(
            id=row["id"], pipeline_run_id=row["pipeline_run_id"],
            candidate_id=row["candidate_id"], symbol=row["symbol"], title=row["title"],
            thesis=row["thesis"], evidence_summary=row["evidence_summary"],
            bull_case=json.loads(row["bull_case_json"] or "[]"),
            bear_case=json.loads(row["bear_case_json"] or "[]"),
            falsifiers=json.loads(row["falsifiers_json"] or "[]"),
            confirmation_date=row["confirmation_date"], decision=row["decision"],
            confidence=row["confidence"], entry_low=row["entry_low"],
            entry_high=row["entry_high"], stop_price=row["stop_price"],
            target_price=row["target_price"], position_pct=row["position_pct"],
            risk_reward_ratio=row["risk_reward_ratio"], final_review=row["final_review"],
            created_at=row["created_at"], content=json.loads(row["content_json"] or "{}"),
        )

    # ---- Positions ------------------------------------------------------------
    def add_position(self, position: Position) -> int:
        return self.execute(
            """
            INSERT INTO positions(
                book, symbol, company, quantity, entry_price, current_price, stop_price,
                opened_at, closed_at, thesis, source_decision_id, source_candidate_id,
                theme, weight_key, benchmark_symbol, entry_benchmark_price
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                str(position.book), position.symbol, position.company, position.quantity,
                position.entry_price, position.current_price, position.stop_price,
                _dt(position.opened_at), _dt(position.closed_at), position.thesis,
                position.source_decision_id, position.source_candidate_id, position.theme,
                position.weight_key, position.benchmark_symbol, position.entry_benchmark_price,
            ),
        )

    def list_positions(self, book: str, open_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM positions WHERE book=?"
        params: tuple[Any, ...] = (book,)
        if open_only:
            sql += " AND closed_at IS NULL"
        sql += " ORDER BY opened_at DESC"
        rows = self.fetch_all(sql, params)
        for row in rows:
            row["market_value"] = row["quantity"] * row["current_price"]
            row["pnl"] = row["quantity"] * (row["current_price"] - row["entry_price"])
            row["pnl_pct"] = (row["current_price"] / row["entry_price"] - 1) * 100
        return rows

    def update_position_price(self, position_id: int, price: float) -> None:
        self.execute("UPDATE positions SET current_price=? WHERE id=?", (price, position_id))

    def update_position_market(
        self, position_id: int, price: float, entry_benchmark_price: float | None = None
    ) -> None:
        if entry_benchmark_price is None:
            self.update_position_price(position_id, price)
            return
        self.execute(
            "UPDATE positions SET current_price=?, entry_benchmark_price="
            "COALESCE(entry_benchmark_price, ?) WHERE id=?",
            (price, entry_benchmark_price, position_id),
        )

    def find_open_position(
        self, book: str, *, candidate_id: int | None = None, symbol: str = ""
    ) -> dict[str, Any] | None:
        if candidate_id is not None:
            return self.fetch_one(
                "SELECT * FROM positions WHERE book=? AND source_candidate_id=? "
                "AND closed_at IS NULL LIMIT 1",
                (book, candidate_id),
            )
        return self.fetch_one(
            "SELECT * FROM positions WHERE book=? AND symbol=? AND closed_at IS NULL LIMIT 1",
            (book, symbol),
        )

    def add_position_snapshot(
        self, position_id: int, captured_at: datetime, price: float,
        benchmark_price: float, return_pct: float, benchmark_return_pct: float,
        excess_return_pct: float, drawdown_pct: float,
    ) -> int:
        return self.execute(
            """
            INSERT OR IGNORE INTO position_snapshots(
                position_id, captured_at, price, benchmark_price, return_pct,
                benchmark_return_pct, excess_return_pct, drawdown_pct
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                position_id, _dt(captured_at), price, benchmark_price, return_pct,
                benchmark_return_pct, excess_return_pct, drawdown_pct,
            ),
        )

    def list_position_snapshots(self, position_id: int | None = None) -> list[dict[str, Any]]:
        if position_id is None:
            return self.fetch_all(
                "SELECT * FROM position_snapshots ORDER BY captured_at DESC, id DESC"
            )
        return self.fetch_all(
            "SELECT * FROM position_snapshots WHERE position_id=? "
            "ORDER BY captured_at ASC, id ASC",
            (position_id,),
        )

    def performance_review_exists(self, position_id: int, window_days: int) -> bool:
        return self.fetch_one(
            "SELECT id FROM performance_reviews WHERE position_id=? AND window_days=?",
            (position_id, window_days),
        ) is not None

    def add_performance_review(
        self, position_id: int, window_days: int, evaluated_at: datetime,
        learning_event_id: int | None,
    ) -> int:
        return self.execute(
            """
            INSERT OR IGNORE INTO performance_reviews(
                position_id, window_days, evaluated_at, learning_event_id
            ) VALUES(?,?,?,?)
            """,
            (position_id, window_days, _dt(evaluated_at), learning_event_id),
        )

    def list_performance_reviews(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM performance_reviews ORDER BY evaluated_at DESC, id DESC"
        )

    # ---- Calendar and learning ------------------------------------------------
    def add_confirmation(self, item: ConfirmationItem) -> int:
        return self.execute(
            """
            INSERT INTO confirmations(
                candidate_id, symbol, title, due_date, evidence_required, status, result, created_at
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                item.candidate_id, item.symbol, item.title, _dt(item.due_date),
                item.evidence_required, item.status, item.result, _dt(item.created_at),
            ),
        )

    def list_confirmations(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM confirmations ORDER BY due_date ASC, id ASC"
        )

    def update_confirmation(self, item_id: int, status: str, result: str) -> None:
        self.execute(
            "UPDATE confirmations SET status=?, result=? WHERE id=?", (status, result, item_id)
        )

    def add_learning_event(self, event: LearningEvent) -> int:
        return self.execute(
            """
            INSERT INTO learning_events(
                event_type, symbol, theme, observed_return_pct, benchmark_return_pct,
                weight_key, weight_delta, reason, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                event.event_type, event.symbol, event.theme, event.observed_return_pct,
                event.benchmark_return_pct, event.weight_key, event.weight_delta,
                event.reason, _dt(event.created_at),
            ),
        )

    def list_learning_events(self) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM learning_events ORDER BY created_at DESC, id DESC"
        )

    def save_weight_version(
        self, weights: dict[str, float], status: str, reason: str, sample_count: int
    ) -> int:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS version FROM learning_weight_versions"
            ).fetchone()
            version = int(row["version"] if row else 0) + 1
            if status == "proposed":
                conn.execute(
                    "UPDATE learning_weight_versions SET status='superseded' "
                    "WHERE status='proposed'"
                )
            cur = conn.execute(
                """
                INSERT INTO learning_weight_versions(
                    version, status, weights_json, reason, sample_count, created_at
                ) VALUES(?,?,?,?,?,?)
                """,
                (
                    version, status, _json(weights), reason, sample_count,
                    _dt(datetime.now()),
                ),
            )
            return int(cur.lastrowid)

    def list_weight_versions(self) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            "SELECT * FROM learning_weight_versions ORDER BY version DESC"
        )
        for row in rows:
            row["weights"] = json.loads(row.pop("weights_json") or "{}")
        return rows

    def active_weights(self) -> dict[str, float] | None:
        row = self.fetch_one(
            "SELECT weights_json FROM learning_weight_versions WHERE status='active' "
            "ORDER BY version DESC LIMIT 1"
        )
        return json.loads(row["weights_json"]) if row else None

    def activate_weight_version(self, version_id: int) -> None:
        with self.transaction() as conn:
            target = conn.execute(
                "SELECT id, status FROM learning_weight_versions WHERE id=?", (version_id,)
            ).fetchone()
            if not target:
                raise ValueError(f"学习权重版本不存在：{version_id}")
            conn.execute(
                "UPDATE learning_weight_versions SET status='superseded' "
                "WHERE status IN ('active', 'proposed') AND id<>?",
                (version_id,),
            )
            conn.execute(
                "UPDATE learning_weight_versions SET status='active', activated_at=? WHERE id=?",
                (_dt(datetime.now()), version_id),
            )

    # ---- Scheduled scans ------------------------------------------------------
    def scheduled_scan_claimed(self, run_date: str, slot_name: str) -> bool:
        return self.fetch_one(
            "SELECT id FROM scheduled_scan_runs WHERE run_date=? AND slot_name=?",
            (run_date, slot_name),
        ) is not None

    def claim_scheduled_scan(
        self, run_date: str, slot_name: str, scheduled_at: datetime,
        started_at: datetime | None = None,
    ) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO scheduled_scan_runs(
                    run_date, slot_name, scheduled_at, started_at, status
                ) VALUES(?,?,?,?,?)
                """,
                (
                    run_date, slot_name, _dt(scheduled_at),
                    _dt(started_at or datetime.now()), "运行中",
                ),
            )
            return cur.rowcount > 0

    def complete_scheduled_scan(
        self, run_date: str, slot_name: str, status: str,
        result: dict[str, Any] | None = None, error: str = "",
        ended_at: datetime | None = None,
    ) -> None:
        self.execute(
            """
            UPDATE scheduled_scan_runs
            SET ended_at=?, status=?, result_json=?, error=?
            WHERE run_date=? AND slot_name=?
            """,
            (
                _dt(ended_at or datetime.now()), status, _json(result or {}), error,
                run_date, slot_name,
            ),
        )

    def list_scheduled_scans(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            "SELECT * FROM scheduled_scan_runs ORDER BY scheduled_at DESC LIMIT ?", (limit,)
        )
        for row in rows:
            row["result"] = json.loads(row.pop("result_json") or "{}")
        return rows

    # ---- Health and budget ----------------------------------------------------
    def upsert_source_health(self, source_name: str, status: str, latency_ms: int,
                             last_success_at: datetime | None, last_error: str,
                             records_today: int, quality_score: float) -> None:
        self.execute(
            """
            INSERT INTO source_health(
                source_name, status, latency_ms, last_success_at, last_error,
                records_today, quality_score
            ) VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(source_name) DO UPDATE SET
                status=excluded.status, latency_ms=excluded.latency_ms,
                last_success_at=excluded.last_success_at, last_error=excluded.last_error,
                records_today=excluded.records_today, quality_score=excluded.quality_score
            """,
            (
                source_name, status, latency_ms, _dt(last_success_at), last_error,
                records_today, quality_score,
            ),
        )

    def list_source_health(self) -> list[dict[str, Any]]:
        return self.fetch_all("SELECT * FROM source_health ORDER BY source_name")

    def add_budget_item(self, occurred_at: datetime, category: str, provider: str, model: str,
                        agent_id: str, pipeline_run_id: str, input_tokens: int,
                        output_tokens: int, cost_cny: float, note: str = "") -> int:
        return self.execute(
            """
            INSERT INTO budget_ledger(
                occurred_at, category, provider, model, agent_id, pipeline_run_id,
                input_tokens, output_tokens, cost_cny, note
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                _dt(occurred_at), category, provider, model, agent_id, pipeline_run_id,
                input_tokens, output_tokens, cost_cny, note,
            ),
        )

    def month_cost(self, year_month: str | None = None) -> float:
        prefix = year_month or datetime.now().strftime("%Y-%m")
        row = self.fetch_one(
            "SELECT COALESCE(SUM(cost_cny), 0) AS cost FROM budget_ledger WHERE occurred_at LIKE ?",
            (f"{prefix}%",),
        )
        return float(row["cost"] if row else 0.0)

    def list_budget_items(self, limit: int = 500) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT * FROM budget_ledger ORDER BY occurred_at DESC LIMIT ?", (limit,)
        )

    # ---- Backtests and settings ----------------------------------------------
    def save_backtest(self, name: str, spec: dict[str, Any], result: BacktestResult) -> int:
        return self.execute(
            "INSERT INTO backtest_runs(name, created_at, spec_json, result_json) VALUES(?,?,?,?)",
            (name, _dt(datetime.now()), _json(spec), result.model_dump_json()),
        )

    def list_backtests(self) -> list[dict[str, Any]]:
        rows = self.fetch_all("SELECT * FROM backtest_runs ORDER BY created_at DESC")
        for row in rows:
            row["spec"] = json.loads(row.pop("spec_json") or "{}")
            row["result"] = json.loads(row.pop("result_json") or "{}")
        return rows

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            """
            INSERT INTO settings(key, value_json, updated_at) VALUES(?,?,?)
            ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                updated_at=excluded.updated_at
            """,
            (key, _json(value), _dt(datetime.now())),
        )

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.fetch_one("SELECT value_json FROM settings WHERE key=?", (key,))
        return json.loads(row["value_json"]) if row else default
