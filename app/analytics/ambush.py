from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.domain.models import AmbushGate, Candidate


@dataclass(frozen=True)
class AmbushEvaluation:
    gates: list[AmbushGate]
    total_score: float
    status: str
    reasons: list[str]


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def evaluate_candidate(candidate: Candidate, settings: dict[str, Any], today: date | None = None) -> AmbushEvaluation:
    today = today or date.today()
    days_to_confirmation = (candidate.confirmation_date - today).days
    min_days = int(settings.get("confirmation_days_min", 7))
    max_days = int(settings.get("confirmation_days_max", 150))
    max_heat = float(settings.get("theme_heat_max", 58))
    max_price_pct = float(settings.get("low_zone_percentile_max", 35))

    confirmation_pass = min_days <= days_to_confirmation <= max_days
    heat_pass = candidate.theme_heat <= max_heat
    price_pass = candidate.price_percentile_120d <= max_price_pct
    gates = [
        AmbushGate(
            name="未来确认时刻",
            passed=confirmation_pass,
            value=f"{days_to_confirmation} 天后",
            reason=f"要求位于 {min_days}–{max_days} 天窗口内",
        ),
        AmbushGate(
            name="主题未过热",
            passed=heat_pass,
            value=f"热度 {candidate.theme_heat:.1f}",
            reason=f"要求热度不高于 {max_heat:.1f}",
        ),
        AmbushGate(
            name="120日低位区",
            passed=price_pass,
            value=f"区间分位 {candidate.price_percentile_120d:.1f}%",
            reason=f"要求不高于 {max_price_pct:.1f}%",
        ),
    ]
    weights = settings.get("weights", {})
    score = (
        candidate.industry_chain_score * float(weights.get("industry_chain", 0.22))
        + _clamp(100 - abs(days_to_confirmation - 60) * 0.65)
        * float(weights.get("confirmation_clarity", 0.20))
        + _clamp(100 - candidate.price_percentile_120d)
        * float(weights.get("price_location", 0.18))
        + candidate.financial_inflection_score
        * float(weights.get("financial_inflection", 0.16))
        + candidate.evidence_quality_score
        * float(weights.get("evidence_quality", 0.14))
        + _clamp(100 - candidate.crowding_score)
        * float(weights.get("crowding_inverse", 0.10))
    )
    gate_pass_count = sum(gate.passed for gate in gates)
    required = int(settings.get("gate_pass_required", 3))
    if gate_pass_count == required and score >= 72:
        status = "产业埋伏池·优先"
    elif gate_pass_count == required:
        status = "产业埋伏池·观察"
    elif gate_pass_count == required - 1 and score >= 55:
        status = "等待补齐闸门"
    else:
        status = "不入池"
    reasons = [gate.reason for gate in gates if not gate.passed]
    if not reasons:
        reasons.append("三道闸门均通过，仍需完成证据审计和风险评估")
    return AmbushEvaluation(gates=gates, total_score=round(_clamp(score), 2), status=status, reasons=reasons)
