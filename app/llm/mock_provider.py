from __future__ import annotations

import json
import time
from typing import Any

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider


class MockProvider(LLMProvider):
    name = "mock"

    def __init__(self, model_config: dict[str, Any] | None = None) -> None:
        self.model_config = model_config or {}

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        data = self._build_output(request)
        text = json.dumps(data, ensure_ascii=False, indent=2)
        latency = max(4, int((time.perf_counter() - started) * 1000))
        return LLMResponse(
            text=text,
            json_data=data,
            provider=self.name,
            model=model,
            input_tokens=max(50, sum(len(item.content) for item in request.messages) // 2),
            output_tokens=max(40, len(text) // 2),
            latency_ms=latency,
            cost_cny=0.0,
            raw={"demo": True},
        )

    @staticmethod
    def _build_output(request: LLMRequest) -> dict[str, Any]:
        meta = request.metadata
        agent_id = str(meta.get("agent_id", "demo"))
        signal = meta.get("signal", {}) or {}
        candidate = meta.get("candidate", {}) or {}
        title = signal.get("title") or candidate.get("company") or "演示候选"
        crowding = float(signal.get("crowding_score", candidate.get("crowding_score", 50)) or 0)
        independence = float(signal.get("independence_score", 65) or 0)
        total_score = float(candidate.get("total_score", 65) or 0)
        price_pct = float(candidate.get("price_percentile_120d", 40) or 0)
        heat = float(candidate.get("theme_heat", signal.get("heat_score", 50)) or 0)
        gate_pass = sum(1 for gate in candidate.get("gates", []) if gate.get("passed"))
        common: dict[str, Any] = {
            "agent_id": agent_id,
            "subject": title,
            "facts": ["该输出来自内置演示引擎", "事实、推断与未知应分开记录"],
            "unknowns": ["真实公告与行情需启用数据源后复核"],
            "confidence": round(min(88.0, max(35.0, (independence + total_score) / 2)), 1),
        }

        if agent_id == "trend_radar":
            common.update({
                "summary": "信号具备一定跨来源一致性；热度只用于拥挤度判断，不直接作为买入理由。",
                "trend": "待产业链确认",
                "independence_score": independence,
                "crowding_score": crowding,
                "theme_age_days": signal.get("theme_age_days", 0),
                "action": "进入情报委员会" if independence >= 50 else "观察池",
            })
        elif agent_id == "evidence_auditor":
            official = sum(1 for item in signal.get("evidence", []) if item.get("official"))
            common.update({
                "summary": f"已检查证据条目，官方来源 {official} 条。",
                "official_evidence_count": official,
                "independent_source_count": signal.get("source_count", 0),
                "stale_evidence": [],
                "audit_pass": official >= 1,
            })
        elif agent_id == "catalyst_mapper":
            common.update({
                "summary": "催化应沿产业链逐层映射，并为每一层设置确认时刻。",
                "benefit_path": ["需求/扩产", "设备订单", "上游零部件与耗材", "财报确认"],
                "candidate_symbols": [candidate.get("symbol") or signal.get("symbol") or "DEMO001"],
                "mapping_risk": "仅凭关键词可能把弱相关公司误映射为受益标的",
            })
        elif agent_id == "counter_evidence":
            common.update({
                "summary": "反证重点是订单不落地、产能爬坡延迟、价格下跌与报表滞后。",
                "counter_evidence": ["需求可能只是预期而非订单", "高热度可能已经计价"],
                "falsifiers": ["确认日未见合同负债或订单改善", "毛利率继续恶化"],
            })
        elif agent_id == "opportunity_window":
            common.update({
                "summary": "当前更适合等待确认，而非追逐当日热点。",
                "urgency": "中",
                "confirmation_date": candidate.get("confirmation_date", ""),
                "days_window": "7-150",
            })
        elif agent_id == "crowding_auditor":
            common.update({
                "summary": "主题热度与来源独立性分开计分；同源转载不算多个独立证据。",
                "crowding_score": crowding,
                "platform_concentration": round(crowding / 100, 2),
                "warning": crowding >= 72 or heat >= 72,
                "use": "拥挤度报警，不作选股器",
            })
        elif agent_id == "intelligence_director":
            admitted = independence >= 50 and crowding < 82
            common.update({
                "summary": "只裁定是否值得深研，不生成交易指令。",
                "admitted": admitted,
                "pool": "深研候选" if admitted else "观察池",
                "missing_items": [] if admitted else ["跨来源证据或拥挤度条件不足"],
            })
        elif agent_id in {"macro_analyst", "market_analyst", "capital_flow_analyst"}:
            common.update({
                "summary": "环境未形成单一方向结论，需使用相对基准和风险预算约束。",
                "stance": "中性",
                "positive": ["相对强弱可继续跟踪"],
                "negative": ["缺少实时流动性或资金字段"],
            })
        elif agent_id == "industry_analyst":
            common.update({
                "summary": "产业逻辑必须从扩产/排产传导到订单，再由报表数据确认。",
                "chain": ["上游信号", "订单/交付", "合同负债", "利润和现金流"],
                "confirmation_points": ["招标开标", "产能爬坡", "定期报告"],
                "chain_score": candidate.get("industry_chain_score", 70),
            })
        elif agent_id == "technical_analyst":
            common.update({
                "summary": "价格处于120日区间的相对位置，技术图仅用于选时和无效点。",
                "price_percentile_120d": price_pct,
                "pattern": "低位整理" if price_pct <= 35 else "中高位震荡",
                "invalid_level": "跌破近期结构低点",
            })
        elif agent_id == "fundamental_analyst":
            common.update({
                "summary": "盈利拐点、现金回收和研发投入需要同时验证，不能只看净利润增速。",
                "one_profit_five_rates": {
                    "profit_total": "待接入财报",
                    "roe": "待接入财报",
                    "debt_ratio": "待接入财报",
                    "rd_intensity": "待接入财报",
                    "labor_productivity": "非上市公司公开字段常缺失",
                    "cash_collection_rate": "待接入财报",
                },
                "inflection_score": candidate.get("financial_inflection_score", 60),
            })
        elif agent_id == "fundamental_researcher":
            common.update({
                "summary": "深研要求官方文件、产业数据和公司披露交叉验证。",
                "verified": ["演示数据结构完整"],
                "unverified": ["真实订单、合同负债与经营现金流"],
                "research_grade": "B-（演示）",
            })
        elif agent_id == "momentum_director":
            common.update({
                "summary": "低位与未过热更有利；若热点发酵并拥挤，应从入场信号转为退出提醒。",
                "direction": "观察",
                "decay_risk": "高" if heat > 70 else "中",
                "heat_score": heat,
            })
        elif agent_id == "systemic_risk_director":
            common.update({
                "summary": "已列出可能推翻共识的系统性风险。",
                "risks": ["政策与监管变化", "产业资本开支下修", "大盘流动性收缩"],
                "red_flags": ["证据过期时禁止形成买入候选"],
            })
        elif agent_id == "portfolio_risk_manager":
            rr = 2.2 if total_score >= 65 else 1.5
            common.update({
                "summary": "按风险预算计算仓位，风险收益比不足2时不得升级。",
                "risk_reward_ratio": rr,
                "position_pct": min(12.0, max(0.0, (total_score - 50) / 2)),
                "stop_method": "近期结构低点与2倍ATR取更保守者",
                "pass": rr >= 2.0,
            })
        elif agent_id == "contrarian_analyst":
            common.update({
                "summary": "检查是否因市场悲观而低估，但低位本身不是买入理由。",
                "contrarian_case": ["产业确认在未来且市场关注度低"],
                "value_trap_risk": ["价格低可能对应基本面继续恶化"],
            })
        elif agent_id == "decision_manager":
            if gate_pass >= 3 and total_score >= 72 and crowding < 72:
                decision = "买入候选"
            elif total_score >= 52 and crowding < 88:
                decision = "观望"
            else:
                decision = "否决"
            common.update({
                "summary": f"结构化审查结果为“{decision}”；真实数据不足时不得直接执行。",
                "decision": decision,
                "entry_range": [9.8, 10.2] if decision == "买入候选" else [],
                "stop_price": 9.2 if decision == "买入候选" else None,
                "target_price": 12.4 if decision == "买入候选" else None,
                "position_pct": 8.0 if decision == "买入候选" else 0.0,
                "conditions": ["人工确认", "证据未过期", "风险收益比不少于2"],
            })
        elif agent_id == "buffett_reviewer":
            approved = total_score >= 72
            common.update({
                "summary": "终审关注生意质量、护城河与自由现金流；演示数据无法完成真实终审。",
                "moat": "待验证",
                "free_cash_flow": "待验证",
                "capital_allocation": "待验证",
                "verdict": "附条件通过" if approved else "保持观望",
                "approved": approved,
            })
        elif agent_id == "performance_tracker":
            common.update({
                "summary": "将候选同时纳入纸面组合或影子组合，跟踪相对沪深300表现。",
                "tracking_windows": [1, 2, 5, 10, 20, 60],
                "metrics": ["收益率", "最大回撤", "超额收益", "命中率"],
            })
        elif agent_id == "daily_auditor":
            common.update({
                "summary": "已检查数据健康、证据时效和预算；演示模式不访问外网。",
                "data_health": "演示源正常",
                "stale_items": 0,
                "budget_status": "正常",
            })
        elif agent_id == "monthly_evolution":
            common.update({
                "summary": "用影子组合识别错过机会和误判，权重修改必须留版本与回放结果。",
                "rules": ["错过机会提高对应催化关注度", "误判降低权重", "防止单季度过拟合"],
                "weight_changes": [],
            })
        elif agent_id == "cfo":
            common.update({
                "summary": "预算不会驱动强制交易；只衡量研究成本和过度保守的机会成本。",
                "monthly_budget_cny": meta.get("monthly_budget_cny", 1500),
                "estimated_run_cost_cny": 0.0,
                "action": "保持演示路由",
            })
        else:
            common.update({"summary": "演示输出完成。"})
        return common
