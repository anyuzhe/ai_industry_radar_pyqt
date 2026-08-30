from __future__ import annotations

import math

from app.core.config import AppConfig
from app.core.database import Database
from app.domain.models import LearningEvent


class LearningService:
    def __init__(self, db: Database, config: AppConfig | None = None) -> None:
        self.db = db
        self.config = config

    def seed_demo(self) -> None:
        if self.db.table_count("learning_events") > 0:
            return
        self.db.add_learning_event(LearningEvent(
            event_type="误判样例",
            symbol="D003",
            theme="机器人热点",
            observed_return_pct=-9.0,
            benchmark_return_pct=-1.2,
            weight_key="crowding_inverse",
            weight_delta=0.03,
            reason="演示：高热度、同源转载且缺少官方证据，影子组合跑输基准。",
        ))
        self.db.add_learning_event(LearningEvent(
            event_type="错过机会样例",
            symbol="D002",
            theme="电池材料",
            observed_return_pct=6.1,
            benchmark_return_pct=1.4,
            weight_key="financial_inflection",
            weight_delta=0.02,
            reason="演示：财务拐点线索有效，后续应提高现金流与毛利率同步改善的权重。",
        ))

    def register_replay(self, symbol: str, theme: str, selected: bool,
                        observed_return_pct: float, benchmark_return_pct: float,
                        weight_key: str) -> int:
        excess = observed_return_pct - benchmark_return_pct
        threshold = float(
            self.config.get("learning.excess_threshold_pct", 5.0) if self.config else 5.0
        )
        if not selected and excess > threshold:
            event_type, delta = "错过机会", 0.02
            reason = f"未入选后超额收益 {excess:.2f}%，提高对应规则关注度。"
        elif selected and excess < -threshold:
            event_type, delta = "误判", -0.02
            reason = f"入选后超额收益 {excess:.2f}%，降低对应规则权重。"
        else:
            event_type, delta = "中性样本", 0.0
            reason = f"相对基准 {excess:.2f}%，暂不修改权重。"
        return self.db.add_learning_event(LearningEvent(
            event_type=event_type, symbol=symbol, theme=theme,
            observed_return_pct=observed_return_pct,
            benchmark_return_pct=benchmark_return_pct,
            weight_key=weight_key, weight_delta=delta, reason=reason,
        ))

    def effective_weights(self) -> dict[str, float]:
        active = self.db.active_weights()
        if active:
            return {str(key): float(value) for key, value in active.items()}
        configured = (
            self.config.get("ambush_pool.weights", {}) if self.config else {}
        )
        return {str(key): float(value) for key, value in dict(configured).items()}

    def propose_weight_update(self, force: bool = False) -> dict | None:
        """Build a bounded, versioned proposal from completed performance reviews.

        Proposals never become active automatically. This keeps the learning loop
        auditable and prevents a short market regime from silently changing live rules.
        """
        events = [
            row for row in reversed(self.db.list_learning_events())
            if abs(float(row["weight_delta"])) > 0
        ]
        versions = self.db.list_weight_versions()
        previous = versions[0] if versions else None
        consumed_count = int(previous["sample_count"]) if previous else 0
        new_events = events[consumed_count:]
        if not new_events:
            return None
        min_samples = int(
            self.config.get("learning.minimum_samples_for_proposal", 4)
            if self.config else 4
        )
        if not force and len(new_events) < min_samples:
            return None

        configured = {
            str(key): float(value)
            for key, value in dict(
                self.config.get("ambush_pool.weights", {}) if self.config else {}
            ).items()
        }
        if previous:
            base = {
                str(key): float(value)
                for key, value in dict(previous.get("weights") or {}).items()
            }
        else:
            base = configured
        if not base:
            return None
        grouped: dict[str, list[float]] = {}
        for row in new_events:
            key = str(row["weight_key"])
            if key in base:
                grouped.setdefault(key, []).append(float(row["weight_delta"]))

        max_step = float(
            self.config.get("learning.max_weight_step_per_version", 0.04)
            if self.config else 0.04
        )
        minimum_weight = float(
            self.config.get("learning.minimum_weight", 0.03) if self.config else 0.03
        )
        proposed = dict(base)
        for key, deltas in grouped.items():
            # More samples increase confidence sub-linearly; every version remains bounded.
            raw_step = sum(deltas) / max(1.0, math.sqrt(len(deltas)))
            step = max(-max_step, min(max_step, raw_step))
            proposed[key] = max(minimum_weight, base[key] + step)
        total = sum(proposed.values())
        if total <= 0:
            return None
        proposed = {key: round(value / total, 6) for key, value in proposed.items()}
        reason = "；".join(
            f"{key} {sum(values):+.3f}（{len(values)}样本）"
            for key, values in sorted(grouped.items())
        ) or "没有可映射的非中性学习事件"
        version_id = self.db.save_weight_version(
            proposed, status="proposed", reason=reason, sample_count=len(events)
        )
        return next(
            (row for row in self.db.list_weight_versions() if int(row["id"]) == version_id),
            None,
        )

    def activate_latest_proposal(self) -> dict:
        proposal = next(
            (row for row in self.db.list_weight_versions() if row["status"] == "proposed"),
            None,
        )
        if proposal is None:
            raise ValueError("没有待应用的学习权重建议")
        self.db.activate_weight_version(int(proposal["id"]))
        return next(
            row for row in self.db.list_weight_versions()
            if int(row["id"]) == int(proposal["id"])
        )
