from __future__ import annotations

from typing import Any


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def one_profit_five_rates(financials: dict[str, Any]) -> dict[str, float | None]:
    """Calculate a listed-company approximation of the SASAC 'one profit, five rates'.

    Full labor productivity is rarely available in standard listed-company feeds, so it
    is returned only when employee count and value-added data are provided. The 2025
    operating cash metric can be represented as cash collection rate.
    """
    revenue = _num(financials.get("revenue"))
    profit_total = _num(financials.get("profit_total"))
    net_profit = _num(financials.get("net_profit"))
    equity = _num(financials.get("average_equity") or financials.get("equity"))
    assets = _num(financials.get("assets"))
    liabilities = _num(financials.get("liabilities"))
    rd = _num(financials.get("rd_expense"))
    cash_from_sales = _num(financials.get("cash_received_from_sales"))
    value_added = _num(financials.get("value_added"))
    employees = _num(financials.get("employees"))
    return {
        "profit_total": profit_total,
        "roe": safe_ratio(net_profit, equity),
        "debt_ratio": safe_ratio(liabilities, assets),
        "rd_intensity": safe_ratio(rd, revenue),
        "labor_productivity": safe_ratio(value_added, employees),
        "cash_collection_rate": safe_ratio(cash_from_sales, revenue),
    }


def financial_inflection_score(current: dict[str, Any], previous: dict[str, Any]) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    current_profit = _num(current.get("net_profit"))
    previous_profit = _num(previous.get("net_profit"))
    if current_profit is not None and previous_profit is not None:
        if previous_profit < 0 <= current_profit:
            score += 35
            reasons.append("净利润由负转正")
        elif current_profit > previous_profit:
            score += 15
            reasons.append("净利润改善")
    current_margin = _num(current.get("gross_margin"))
    previous_margin = _num(previous.get("gross_margin"))
    if current_margin is not None and previous_margin is not None and current_margin > previous_margin:
        score += min(25, (current_margin - previous_margin) * 100)
        reasons.append("毛利率改善")
    current_cash = _num(current.get("operating_cash_flow"))
    previous_cash = _num(previous.get("operating_cash_flow"))
    if current_cash is not None and previous_cash is not None and current_cash > previous_cash:
        score += 20
        reasons.append("经营现金流改善")
    current_contract = _num(current.get("contract_liabilities"))
    previous_contract = _num(previous.get("contract_liabilities"))
    if current_contract is not None and previous_contract not in (None, 0):
        growth = current_contract / previous_contract - 1
        if growth > 0.10:
            score += min(20, growth * 50)
            reasons.append("合同负债增长")
    return round(min(100.0, score), 2), reasons or ["未检测到明确拐点"]


def _num(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
