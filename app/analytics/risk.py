from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskPlan:
    entry_price: float
    stop_price: float
    target_price: float
    risk_per_share: float
    reward_per_share: float
    risk_reward_ratio: float
    max_position_value: float
    suggested_quantity: int
    suggested_position_pct: float
    passed: bool
    reasons: list[str]


def build_risk_plan(
    capital: float,
    entry_price: float,
    structure_stop: float,
    atr: float,
    target_price: float,
    max_single_position_pct: float = 15.0,
    risk_budget_pct: float = 0.8,
    min_rr: float = 2.0,
    atr_multiple: float = 2.0,
    lot_size: int = 100,
) -> RiskPlan:
    atr_stop = entry_price - atr * atr_multiple
    stop_price = max(0.01, min(structure_stop, atr_stop) if structure_stop > 0 else atr_stop)
    risk_per_share = max(0.0, entry_price - stop_price)
    reward_per_share = max(0.0, target_price - entry_price)
    rr = reward_per_share / risk_per_share if risk_per_share > 0 else 0.0
    max_position_value = capital * max_single_position_pct / 100
    risk_budget = capital * risk_budget_pct / 100
    quantity_by_value = int(max_position_value // entry_price)
    quantity_by_risk = int(risk_budget // risk_per_share) if risk_per_share > 0 else 0
    quantity = min(quantity_by_value, quantity_by_risk)
    quantity = max(0, quantity // lot_size * lot_size)
    position_pct = quantity * entry_price / capital * 100 if capital > 0 else 0.0
    reasons: list[str] = []
    if rr < min_rr:
        reasons.append(f"风险收益比 {rr:.2f} 低于最低要求 {min_rr:.2f}")
    if quantity < lot_size:
        reasons.append("按风险预算不足一手")
    if stop_price >= entry_price:
        reasons.append("止损价必须低于入场价")
    return RiskPlan(
        entry_price=round(entry_price, 3), stop_price=round(stop_price, 3),
        target_price=round(target_price, 3), risk_per_share=round(risk_per_share, 3),
        reward_per_share=round(reward_per_share, 3), risk_reward_ratio=round(rr, 2),
        max_position_value=round(max_position_value, 2), suggested_quantity=quantity,
        suggested_position_pct=round(position_pct, 2), passed=not reasons, reasons=reasons,
    )
