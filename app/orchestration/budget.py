from __future__ import annotations

from dataclasses import dataclass

from app.core.config import AppConfig
from app.core.database import Database


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    spent_cny: float
    budget_cny: float
    remaining_cny: float
    recommended_route: str
    reason: str


class BudgetGuard:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db

    def check(self, proposed_cost_cny: float, route: str) -> BudgetDecision:
        spent = self.db.month_cost()
        budget = float(self.config.get("budget.monthly_cny", 1500))
        remaining = budget - spent
        if proposed_cost_cny <= max(0, remaining):
            return BudgetDecision(True, spent, budget, remaining, route, "预算充足")
        fallback = "cheap" if bool(
            self.config.get("budget.route_fallback_to_cheaper_model", True)
        ) else route
        return BudgetDecision(
            False, spent, budget, remaining, fallback,
            "预计成本超过月度预算；应降级路由或等待人工批准",
        )
