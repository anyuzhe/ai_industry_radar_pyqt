from __future__ import annotations

import copy
from datetime import date, datetime, timedelta
from typing import Callable, Iterable

from app.analytics.ambush import evaluate_candidate
from app.analytics.crowding import assess_crowding
from app.analytics.fundamental import financial_inflection_score
from app.analytics.technical import technical_snapshot
from app.core.config import AppConfig
from app.core.database import Database
from app.data.base import DataSourceError
from app.data.registry import DataSourceRegistry
from app.domain.models import Candidate, ConfirmationItem, Signal, SignalStatus
from app.services.signal_clustering import (
    ClusteringPolicy,
    cluster_signals,
    evidence_identity,
    merge_signals,
    recalculate_signal_metrics,
    select_best_cluster,
)


class SignalService:
    def __init__(self, config: AppConfig, db: Database, data_sources: DataSourceRegistry) -> None:
        self.config = config
        self.db = db
        self.data_sources = data_sources
        self._candidate_observer: Callable[[list[int]], object] | None = None

    def set_candidate_observer(self, observer: Callable[[list[int]], object] | None) -> None:
        self._candidate_observer = observer

    def ingest_demo(self, reset: bool = False) -> list[int]:
        if not self.config.demo_mode:
            raise DataSourceError(
                "非 DEMO 模式禁止写入或重置演示信号，以免覆盖真实数据。"
            )
        if reset:
            with self.db.transaction() as conn:
                conn.execute("DELETE FROM positions WHERE book='shadow'")
                for table in ("confirmations", "candidates", "evidence", "signals"):
                    conn.execute(f"DELETE FROM {table}")
        if self.db.table_count("signals") > 0:
            return [int(item["id"]) for item in self.db.list_signals()]
        source = self.data_sources.get("mock")
        return list(self.ingest_signals(source.fetch_signals())["signal_ids"])

    def ingest_signals(self, signals: Iterable[Signal], *, rescore: bool = True) -> dict[str, object]:
        """Cluster incoming events and merge their evidence into persistent signals."""
        incoming = list(signals)
        if not incoming:
            return {
                "input_signals": 0, "inserted_signals": 0, "merged_signals": 0,
                "inserted_evidence": 0, "skipped_evidence": 0, "signal_ids": [],
                "candidate_ids": [],
            }
        window_hours = int(self.config.get("clustering.time_window_hours", 72))
        policy = ClusteringPolicy(time_window=timedelta(hours=max(1, window_hours)))
        pending = cluster_signals(incoming, policy=policy)
        existing = [
            signal for row in self.db.list_signals(limit=int(
                self.config.get("clustering.max_existing_clusters", 1000)
            ))
            if (signal := self.db.get_signal(int(row["id"]))) is not None
        ]
        inserted_signals = 0
        merged_signals = 0
        inserted_evidence = 0
        skipped_evidence = 0
        signal_ids: list[int] = []
        for item in pending:
            item = recalculate_signal_metrics(item)
            selection = select_best_cluster(item, existing, policy)
            if selection.index is None:
                signal_id = self.db.insert_signal(item)
                inserted_signals += 1
                inserted_evidence += len(item.evidence)
                persisted = self.db.get_signal(signal_id)
                if persisted is not None:
                    existing.append(persisted)
            else:
                base = existing[selection.index]
                merged = merge_signals(base, item, policy=policy)
                existing_evidence = {evidence_identity(value) for value in base.evidence}
                delta = merged.model_copy(update={
                    "evidence": [
                        value for value in merged.evidence
                        if evidence_identity(value) not in existing_evidence
                    ]
                })
                outcome = self.db.merge_signal(int(base.id or 0), delta)
                signal_id = int(base.id or 0)
                merged_signals += 1
                inserted_evidence += int(outcome["inserted_evidence"])
                skipped_evidence += int(outcome["skipped_evidence"]) + max(
                    0, len(item.evidence) - len(delta.evidence)
                )
                persisted = self.db.get_signal(signal_id)
                if persisted is not None:
                    existing[selection.index] = persisted
            signal_ids.append(signal_id)
        candidate_ids = self.screen_all() if rescore else []
        return {
            "input_signals": len(incoming),
            "inserted_signals": inserted_signals,
            "merged_signals": merged_signals,
            "inserted_evidence": inserted_evidence,
            "skipped_evidence": skipped_evidence,
            "signal_ids": list(dict.fromkeys(signal_ids)),
            "candidate_ids": candidate_ids,
        }

    def ingest_enabled_sources(self, since_hours: int = 48) -> dict[str, object]:
        """Fetch enabled network sources, deduplicate evidence, and rescore candidates.

        A failure in one source does not discard successful records from the others.
        Mock data and local imports are intentionally excluded from this network scan.
        """
        since = datetime.now() - timedelta(hours=max(1, since_hours))
        fetched: list[Signal] = []
        source_counts: dict[str, int] = {}
        errors: dict[str, str] = {}
        sources = self.data_sources.enabled_ingest_sources()
        for source in sources:
            try:
                signals = source.fetch_signals(since=since)
                source_counts[source.name] = len(signals)
                fetched.extend(signals)
            except Exception as exc:
                errors[source.name] = str(exc)
        # Persist source evidence first, then screen separately so a market-data
        # failure is reported in the scan result instead of being swallowed or
        # losing otherwise valid disclosure evidence.
        outcome = (
            self.ingest_signals(fetched, rescore=False)
            if fetched else self.ingest_signals([])
        )
        candidate_ids: list[int] = []
        if fetched:
            try:
                candidate_ids = self.screen_all()
            except Exception as exc:
                errors["market_price"] = str(exc)
        outcome["candidate_ids"] = candidate_ids
        signal_ids = [int(value) for value in outcome.get("signal_ids", [])]
        batch_candidate_ids: list[int] = []
        if signal_ids:
            placeholders = ",".join("?" for _ in signal_ids)
            rows = self.db.fetch_all(
                f"SELECT id FROM candidates WHERE signal_id IN ({placeholders}) "
                "ORDER BY total_score DESC, id ASC",
                tuple(signal_ids),
            )
            batch_candidate_ids = [int(row["id"]) for row in rows]
        return {
            "enabled_sources": len(sources),
            "inserted": outcome["inserted_signals"],
            "merged": outcome["merged_signals"],
            "inserted_evidence": outcome["inserted_evidence"],
            "skipped_duplicates": outcome["skipped_evidence"],
            "candidate_count": len(outcome["candidate_ids"]),
            "candidate_ids": outcome["candidate_ids"],
            "batch_candidate_ids": batch_candidate_ids,
            "source_counts": source_counts,
            "errors": errors,
        }

    def _signal_exists(self, signal) -> bool:
        for evidence in signal.evidence:
            if evidence.url:
                found = self.db.fetch_one(
                    "SELECT id FROM evidence WHERE url=? LIMIT 1", (evidence.url,)
                )
            else:
                found = self.db.fetch_one(
                    """
                    SELECT id FROM evidence
                    WHERE source_name=? AND title=? AND substr(published_at, 1, 10)=?
                    LIMIT 1
                    """,
                    (evidence.source_name, evidence.title, evidence.published_at.date().isoformat()),
                )
            if found:
                return True
        return False

    def screen_all(self) -> list[int]:
        candidate_ids: list[int] = []
        for row in self.db.list_signals():
            signal = self.db.get_signal(int(row["id"]))
            if not signal:
                continue
            published_dates = [item.published_at.date() for item in signal.evidence]
            observed_age = (
                max(0, (date.today() - min(published_dates)).days)
                if published_dates else signal.theme_age_days
            )
            theme_age_days = max(signal.theme_age_days, observed_age)
            if theme_age_days != signal.theme_age_days:
                self.db.execute(
                    "UPDATE signals SET theme_age_days=? WHERE id=?",
                    (theme_age_days, int(signal.id or 0)),
                )
                signal = signal.model_copy(update={"theme_age_days": theme_age_days})
            crowd = assess_crowding(
                signal.evidence,
                theme_age_days=signal.theme_age_days,
                heat_score=signal.heat_score,
                hot_days_warning=int(self.config.get("crowding.hot_days_warning", 4)),
                concentration_warning=float(
                    self.config.get("crowding.platform_concentration_warning", 0.62)
                ),
                repeated_phrase_warning=float(
                    self.config.get("crowding.repeated_phrase_warning", 0.70)
                ),
            )
            status = (
                SignalStatus.WATCH
                if crowd.crowding_score >= float(
                    self.config.get("crowding.crowding_block_threshold", 72)
                )
                else SignalStatus.SCREENED
            )
            self.db.update_signal_scores(
                signal.id or 0,
                crowding=crowd.crowding_score,
                independence=crowd.independence_score,
                heat=signal.heat_score,
                status=str(status),
            )
            candidate = self._candidate_from_signal(signal, crowd.crowding_score)
            settings = copy.deepcopy(self.config.get("ambush_pool", {}))
            active_weights = self.db.active_weights()
            if active_weights:
                settings["weights"] = active_weights
            evaluation = evaluate_candidate(candidate, settings)
            candidate = candidate.model_copy(update={
                "gates": evaluation.gates,
                "total_score": evaluation.total_score,
                "status": evaluation.status,
            })
            candidate_id = self.db.upsert_candidate(candidate)
            candidate_ids.append(candidate_id)
            existing = self.db.fetch_one(
                "SELECT id FROM confirmations WHERE candidate_id=? AND title=?",
                (candidate_id, candidate.confirmation_type),
            )
            if not existing:
                self.db.add_confirmation(ConfirmationItem(
                    candidate_id=candidate_id,
                    symbol=candidate.symbol,
                    title=candidate.confirmation_type,
                    due_date=candidate.confirmation_date,
                    evidence_required=self._confirmation_evidence(candidate.symbol),
                ))
        if self._candidate_observer is not None and candidate_ids:
            self._candidate_observer(candidate_ids)
        return candidate_ids

    def _candidate_from_signal(self, signal, crowding_score: float) -> Candidate:
        profiles = {
            "D001": {
                "industry": "半导体设备/洁净流体",
                "days": 45,
                "confirmation": "验证招标、交付与合同负债",
                "price_pct": 24,
                "financial": 76,
                "chain": 90,
            },
            "D002": {
                "industry": "电池材料",
                "days": 60,
                "confirmation": "验证毛利率、现金流与亏损收窄",
                "price_pct": 29,
                "financial": 86,
                "chain": 72,
            },
            "D003": {
                "industry": "机器人概念",
                "days": 12,
                "confirmation": "验证是否存在真实订单或公告",
                "price_pct": 78,
                "financial": 40,
                "chain": 45,
            },
            "D004": {
                "industry": "消费制造",
                "days": 20,
                "confirmation": "股东大会审议注销式回购",
                "price_pct": 32,
                "financial": 68,
                "chain": 62,
            },
        }
        raw: dict = {}
        for evidence in signal.evidence:
            if evidence.raw:
                raw.update(evidence.raw)
        profile = profiles.get(signal.symbol)
        if profile is None:
            confirmation_days = self._number(raw.get("confirmation_days"), 30)
            profile = {
                "industry": str(raw.get("industry") or raw.get("行业") or signal.theme),
                "days": max(1, min(365, int(confirmation_days))),
                "confirmation": str(
                    raw.get("confirmation_type")
                    or raw.get("确认类型")
                    or "产业或财报确认"
                ),
                "price_pct": self._price_percentile(raw, signal.symbol),
                "financial": self._financial_score(raw),
                "chain": self._number(raw.get("industry_chain_score"), 50),
            }
        evidence_dates = [item.published_at.date() for item in signal.evidence]
        confirmation_anchor = (
            max(evidence_dates) if evidence_dates else signal.captured_at.date()
        )
        confirmation_date = confirmation_anchor + timedelta(days=int(profile["days"]))
        raw_confirmation = raw.get("confirmation_date") or raw.get("确认日期")
        if raw_confirmation:
            try:
                confirmation_date = date.fromisoformat(str(raw_confirmation)[:10])
            except ValueError:
                pass
        evidence_quality = (
            sum(item.quality_score for item in signal.evidence) / len(signal.evidence) * 100
            if signal.evidence else 0
        )
        return Candidate(
            signal_id=signal.id,
            symbol=signal.symbol or f"SIG{signal.id}",
            company=signal.company or signal.title[:16],
            industry=str(profile["industry"]),
            thesis=signal.summary or signal.title,
            confirmation_date=confirmation_date,
            confirmation_type=str(profile["confirmation"]),
            price_percentile_120d=max(0.0, min(100.0, float(profile["price_pct"]))),
            theme_heat=signal.heat_score,
            financial_inflection_score=max(0.0, min(100.0, float(profile["financial"]))),
            industry_chain_score=max(0.0, min(100.0, float(profile["chain"]))),
            evidence_quality_score=round(evidence_quality, 2),
            crowding_score=crowding_score,
        )

    @staticmethod
    def _number(value, default: float) -> float:
        try:
            number = float(value)
            return default if number != number else number  # NaN check
        except (TypeError, ValueError):
            return default

    def _market_price_percentile(self, symbol: str) -> float:
        if not symbol:
            if self.config.demo_mode:
                return 50.0
            raise DataSourceError("非 DEMO 候选缺少证券代码，无法获取真实行情")
        failures: list[str] = []
        enabled_sources = 0
        for name in ("tushare", "akshare"):
            source_cfg = self.config.sources.get("sources", {}).get(name) or {}
            if not source_cfg.get("enabled", False):
                continue
            enabled_sources += 1
            try:
                frame = self.data_sources.get(name).price_history(
                    symbol, date.today() - timedelta(days=260), date.today()
                )
                return float(technical_snapshot(frame)["price_percentile_120d"])
            except Exception as exc:
                failures.append(f"{name} ({type(exc).__name__})")
        if self.config.demo_mode:
            return 50.0
        if enabled_sources == 0:
            raise DataSourceError(
                "非 DEMO 模式没有启用可提供真实行情的 tushare 或 akshare"
            )
        raise DataSourceError(
            f"{symbol} 的真实行情获取失败：{', '.join(failures)}"
        )

    def _price_percentile(self, raw: dict, symbol: str) -> float:
        direct = raw.get("price_percentile_120d")
        if direct is not None:
            return self._number(direct, 50.0)
        return self._market_price_percentile(symbol)

    def _financial_score(self, raw: dict) -> float:
        direct = raw.get("financial_inflection_score")
        if direct is not None:
            return self._number(direct, 50.0)
        fields = (
            "net_profit", "gross_margin", "operating_cash_flow", "contract_liabilities"
        )
        current = {field: raw.get(f"current_{field}") for field in fields}
        previous = {field: raw.get(f"previous_{field}") for field in fields}
        if any(value is not None for value in current.values()) and any(
            value is not None for value in previous.values()
        ):
            score, _ = financial_inflection_score(current, previous)
            return score
        return 50.0

    @staticmethod
    def _confirmation_evidence(symbol: str) -> str:
        return {
            "D001": "招标/开标、供应商订单、合同负债、存货与经营现金流",
            "D002": "毛利率、净利润是否转正、库存、价格和经营现金流",
            "D003": "交易所公告、客户订单、收入贡献及热点退潮后的相对强弱",
            "D004": "股东大会结果、回购实施金额、注销进度和现金流压力",
        }.get(symbol, "官方公告、产业数据和财报字段交叉验证")
