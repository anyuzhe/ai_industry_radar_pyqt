from __future__ import annotations

from datetime import date, timedelta

from app.analytics.ambush import evaluate_candidate
from app.domain.models import Candidate


SETTINGS = {
    "confirmation_days_min": 7,
    "confirmation_days_max": 150,
    "theme_heat_max": 58,
    "low_zone_percentile_max": 35,
    "gate_pass_required": 3,
    "weights": {
        "industry_chain": 0.22,
        "confirmation_clarity": 0.20,
        "price_location": 0.18,
        "financial_inflection": 0.16,
        "evidence_quality": 0.14,
        "crowding_inverse": 0.10,
    },
}


def make_candidate(today: date, *, days: int = 45, heat: float = 35, price: float = 25) -> Candidate:
    return Candidate(
        symbol="D001",
        company="演示公司",
        industry="半导体",
        thesis="演示",
        confirmation_date=today + timedelta(days=days),
        confirmation_type="合同负债确认",
        price_percentile_120d=price,
        theme_heat=heat,
        financial_inflection_score=82,
        industry_chain_score=90,
        evidence_quality_score=88,
        crowding_score=25,
    )


def test_all_three_gates_pass() -> None:
    today = date(2026, 8, 30)
    result = evaluate_candidate(make_candidate(today), SETTINGS, today=today)
    assert all(gate.passed for gate in result.gates)
    assert result.status == "产业埋伏池·优先"
    assert result.total_score >= 72


def test_hot_and_high_price_candidate_is_rejected() -> None:
    today = date(2026, 8, 30)
    result = evaluate_candidate(make_candidate(today, heat=91, price=83), SETTINGS, today=today)
    assert [gate.passed for gate in result.gates] == [True, False, False]
    assert result.status == "不入池"
