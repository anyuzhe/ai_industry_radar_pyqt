from __future__ import annotations

import copy
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Callable

from app.agents.definitions import load_agent_definitions
from app.agents.runner import AgentRunner
from app.analytics.charting import render_candlestick
from app.analytics.risk import build_risk_plan
from app.analytics.technical import technical_snapshot
from app.core.config import AppConfig
from app.core.database import Database
from app.data.base import DataSourceError
from app.data.registry import DataSourceRegistry
from app.domain.models import (
    AgentDefinition,
    AgentRun,
    AgentStatus,
    Candidate,
    DecisionLabel,
    PipelineEvent,
    ResearchReport,
    Signal,
)
from app.llm.registry import LLMRegistry


logger = logging.getLogger(__name__)


class PipelineCancelled(RuntimeError):
    pass


class PipelineEngine:
    def __init__(self, config: AppConfig, db: Database, llm: LLMRegistry,
                 data_sources: DataSourceRegistry) -> None:
        self.config = config
        self.db = db
        self.llm = llm
        self.data_sources = data_sources
        self.definitions = load_agent_definitions(config)
        self.runner = AgentRunner(config, db, llm)
        self._cancel = threading.Event()
        self._progress_lock = threading.Lock()
        self._execution_lock = threading.Lock()
        self._completed = 0
        self._on_event: Callable[[PipelineEvent], None] | None = None
        self._run_id = ""

    def cancel(self) -> None:
        self._cancel.set()

    def run(self, signal_id: int | None = None, candidate_id: int | None = None,
            on_event: Callable[[PipelineEvent], None] | None = None) -> ResearchReport:
        if not self._execution_lock.acquire(blocking=False):
            raise RuntimeError("已有一条深研流水线在运行，请等待其完成。")
        try:
            return self._run_locked(signal_id, candidate_id, on_event)
        finally:
            self._execution_lock.release()

    def _run_locked(
        self,
        signal_id: int | None,
        candidate_id: int | None,
        on_event: Callable[[PipelineEvent], None] | None,
    ) -> ResearchReport:
        self._cancel.clear()
        self._completed = 0
        self._on_event = on_event
        self._run_id = f"RUN-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        signal, candidate = self._load_subject(signal_id, candidate_id)
        self.db.create_pipeline_run(self._run_id, signal.id, candidate.id)
        total_cost = 0.0
        try:
            context = self._build_context(signal, candidate)
            outputs: dict[str, dict] = {}
            groups = [
                [1], [2, 3, 4, 5, 6], [7], [8, 9, 10, 11, 12, 13],
                [14, 15], [16, 17, 18], [19], [20], [21, 22, 23, 24],
            ]
            admitted = True
            for group in groups:
                self._check_cancel()
                if group[0] in range(8, 21) and not admitted:
                    for order in group:
                        definition = self._definition(order)
                        run = self.runner.skipped(
                            definition, self._run_id,
                            "情报总监未批准进入付费深研，按成本闸门跳过。",
                        )
                        outputs[definition.id] = run.output
                        self._finish_event(run)
                    continue
                context["agent_outputs"] = copy.deepcopy(outputs)
                runs = self._run_group(group, context)
                for run in runs:
                    outputs[run.agent_id] = run.output
                    total_cost += run.cost_cny
                failed = [run for run in runs if run.status == AgentStatus.FAILED]
                if failed:
                    names = "、".join(run.agent_name for run in failed)
                    raise RuntimeError(
                        f"必要 Agent 执行失败，研究流水线已终止：{names}"
                    )
                if 7 in group:
                    director = outputs.get("intelligence_director", {})
                    # The paid-research gate fails closed.  A malformed or
                    # incomplete model response must never be interpreted as
                    # approval to spend more calls.
                    admitted = director.get("admitted") is True
                    if candidate.status == "不入池":
                        admitted = False
            report = self._assemble_report(signal, candidate, outputs)
            report_id = self.db.save_report_and_complete_run(
                report,
                total_cost_cny=total_cost,
            )
            report = report.model_copy(update={"id": report_id})
            self._emit("pipeline", "完整流程", AgentStatus.SUCCESS,
                       f"流程完成：{report.decision}", 100)
            return report
        except Exception as exc:
            status = "已取消" if isinstance(exc, PipelineCancelled) else "失败"
            self.db.complete_pipeline_run(
                self._run_id, status, "", total_cost_cny=total_cost, error=str(exc)
            )
            self._emit("pipeline", "完整流程", AgentStatus.FAILED, str(exc), 100)
            raise

    def _load_subject(self, signal_id: int | None, candidate_id: int | None) -> tuple[Signal, Candidate]:
        candidate: Candidate | None = None
        if candidate_id is not None:
            candidate = self.db.get_candidate(candidate_id)
            if not candidate:
                raise ValueError(f"候选不存在：{candidate_id}")
            signal_id = candidate.signal_id
        if signal_id is None:
            rows = self.db.list_candidates(limit=1)
            if not rows:
                raise ValueError("候选池为空，请先导入并筛选信号")
            candidate = self.db.get_candidate(int(rows[0]["id"]))
            signal_id = candidate.signal_id if candidate else None
        if signal_id is None:
            raise ValueError("候选没有关联信号")
        signal = self.db.get_signal(signal_id)
        if not signal:
            raise ValueError(f"信号不存在：{signal_id}")
        if candidate is None:
            row = self.db.fetch_one(
                "SELECT id FROM candidates WHERE signal_id=? ORDER BY total_score DESC LIMIT 1",
                (signal_id,),
            )
            if not row:
                raise ValueError("该信号尚未生成产业埋伏池候选")
            candidate = self.db.get_candidate(int(row["id"]))
        if not candidate:
            raise ValueError("候选加载失败")
        return signal, candidate

    def _build_context(self, signal: Signal, candidate: Candidate) -> dict:
        source = self.data_sources.get("mock") if self.config.demo_mode else self._market_source()
        frame = source.price_history(
            candidate.symbol,
            date.today() - timedelta(days=260),
            date.today(),
        )
        snapshot = technical_snapshot(frame)
        chart_path = self.config.export_dir / "charts" / f"{self._run_id}_{candidate.symbol}.png"
        render_candlestick(frame, chart_path, title=f"{candidate.company} {candidate.symbol}")
        signal_data = signal.model_dump(mode="json")
        candidate_data = candidate.model_dump(mode="json")
        evidence_ids = [item.id for item in signal.evidence]
        evidence_ttl_hours = int(self.config.get("safety.evidence_ttl_hours", 72))
        evidence_ages = {
            str(item.id or index): round(self._evidence_age_hours(item.published_at), 2)
            for index, item in enumerate(signal.evidence, start=1)
        }
        return {
            "pipeline_run_id": self._run_id,
            "as_of": datetime.now().isoformat(),
            "demo_mode": self.config.demo_mode,
            "signal": signal_data,
            "candidate": candidate_data,
            "evidence_ids": evidence_ids,
            "evidence_freshness": {
                "ttl_hours": evidence_ttl_hours,
                "age_hours_by_evidence_id": evidence_ages,
                "stale_evidence_ids": [
                    key for key, age in evidence_ages.items()
                    if age > evidence_ttl_hours
                ],
            },
            "technical_snapshot": snapshot,
            "chart_path": str(chart_path),
            "rule_context": {
                "hotlist_role": "拥挤度报警器，不是选股器",
                "confirmation_window_days": [
                    self.config.get("ambush_pool.confirmation_days_min", 7),
                    self.config.get("ambush_pool.confirmation_days_max", 150),
                ],
                "low_zone_lookback_days": self.config.get("ambush_pool.low_zone_lookback_days", 120),
            },
            "agent_outputs": {},
        }

    def _market_source(self):
        # Mock prices are only valid for the explicitly labelled demo workflow.
        # A production run must stop here instead of turning synthetic candles
        # into apparently actionable entry/stop/target prices.
        for name in ("tushare", "akshare"):
            cfg = (self.config.sources.get("sources", {}).get(name) or {})
            if cfg.get("enabled", False):
                return self.data_sources.get(name)
        raise DataSourceError(
            "非 DEMO 模式未配置真实行情源：请在 config/data_sources.yaml 中启用 "
            "tushare 或 akshare，并完成相应依赖与凭据配置；系统不会回退到 Mock 行情。"
        )

    def _run_group(self, orders: list[int], context: dict) -> list[AgentRun]:
        definitions = [self._definition(order) for order in orders]
        if len(definitions) == 1:
            return [self._run_one(definitions[0], context)]
        max_workers = min(
            len(definitions), int(self.config.get("pipeline.parallel_agents", 6))
        )
        results: list[AgentRun] = []
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="agent") as executor:
            futures = {
                executor.submit(self._run_one, definition, copy.deepcopy(context)): definition
                for definition in definitions
            }
            for future in as_completed(futures):
                self._check_cancel()
                results.append(future.result())
        return sorted(results, key=lambda item: self._definition_by_id(item.agent_id).order)

    def _run_one(self, definition: AgentDefinition, context: dict) -> AgentRun:
        self._check_cancel()
        self._emit(
            definition.id, definition.name, AgentStatus.RUNNING,
            f"{definition.layer} · {definition.route}",
            self._current_progress(),
        )
        run = self.runner.run(definition, self._run_id, context)
        self._finish_event(run)
        return run

    def _finish_event(self, run: AgentRun) -> None:
        with self._progress_lock:
            self._completed += 1
            progress = min(99, round(self._completed / len(self.definitions) * 100))
        message = run.summary if run.status != AgentStatus.FAILED else run.error
        self._emit(run.agent_id, run.agent_name, run.status, message, progress)

    def _current_progress(self) -> int:
        with self._progress_lock:
            return min(99, round(self._completed / len(self.definitions) * 100))

    def _assemble_report(self, signal: Signal, candidate: Candidate,
                         outputs: dict[str, dict]) -> ResearchReport:
        decision_output = outputs.get("decision_manager", {})
        decision_text = str(decision_output.get("decision") or "观望")
        try:
            decision = DecisionLabel(decision_text)
        except ValueError:
            decision = DecisionLabel.WATCH

        source = self.data_sources.get("mock") if self.config.demo_mode else self._market_source()
        prices = source.price_history(
            candidate.symbol, date.today() - timedelta(days=90), date.today()
        )
        snapshot = technical_snapshot(prices)
        entry = float(snapshot["close"])
        atr = float(snapshot["atr14"] or entry * 0.025)
        risk_plan = build_risk_plan(
            capital=100_000,
            entry_price=entry,
            structure_stop=entry * 0.93,
            atr=atr,
            target_price=entry * 1.20,
            max_single_position_pct=float(self.config.get("risk.max_single_position_pct", 15)),
            min_rr=float(self.config.get("risk.min_risk_reward_ratio", 2.0)),
            atr_multiple=float(self.config.get("risk.default_stop_atr_multiple", 2.0)),
        )
        official_count = sum(item.official for item in signal.evidence)
        independent_groups = len({
            item.independent_group or item.source_name for item in signal.evidence
        })
        gates_passed = sum(gate.passed for gate in candidate.gates)
        safety_reasons: list[str] = []
        evidence_ttl_hours = int(self.config.get("safety.evidence_ttl_hours", 72))
        evidence_ages = [
            self._evidence_age_hours(item.published_at) for item in signal.evidence
        ]
        latest_evidence_age = min(evidence_ages) if evidence_ages else None
        if official_count < int(self.config.get("safety.minimum_official_evidence", 1)):
            safety_reasons.append("缺少最低数量的官方证据")
        if independent_groups < int(self.config.get("safety.minimum_independent_sources", 2)):
            safety_reasons.append("独立来源不足")
        if gates_passed < int(self.config.get("ambush_pool.gate_pass_required", 3)):
            safety_reasons.append("产业埋伏池三道闸门未全部通过")
        if bool(self.config.get("safety.block_decision_on_stale_evidence", True)) and (
            latest_evidence_age is None or latest_evidence_age > evidence_ttl_hours
        ):
            safety_reasons.append(
                "最新证据已超过有效期"
                if latest_evidence_age is not None
                else "缺少可验证证据时间"
            )
        if not risk_plan.passed:
            safety_reasons.extend(risk_plan.reasons)
        reviewer = outputs.get("buffett_reviewer", {})
        if (
            decision == DecisionLabel.BUY_CANDIDATE
            and reviewer.get("approved") is not True
        ):
            safety_reasons.append("巴菲特终审未通过")
        if safety_reasons and decision == DecisionLabel.BUY_CANDIDATE:
            decision = DecisionLabel.WATCH

        confidence_values = [
            float(output.get("confidence", 0)) for output in outputs.values()
            if isinstance(output, dict) and output.get("confidence") is not None
        ]
        confidence = sum(confidence_values) / len(confidence_values) if confidence_values else 0.0
        bull_case = [
            f"产业链评分 {candidate.industry_chain_score:.1f}，存在可追踪的传导路径",
            f"120日价格分位 {candidate.price_percentile_120d:.1f}%",
            f"财务拐点评分 {candidate.financial_inflection_score:.1f}",
        ]
        bear_case = [
            *outputs.get("counter_evidence", {}).get("counter_evidence", []),
            *outputs.get("systemic_risk_director", {}).get("risks", []),
        ]
        if safety_reasons:
            bear_case.extend(safety_reasons)
        falsifiers = outputs.get("counter_evidence", {}).get("falsifiers", []) or [
            "确认日未出现订单、合同负债或经营现金流改善",
            "主题热度上升但基本面证据没有同步增强",
        ]
        evidence_summary = (
            f"共 {len(signal.evidence)} 条证据，{independent_groups} 个独立来源组，"
            f"其中官方证据 {official_count} 条；拥挤度 {candidate.crowding_score:.1f}。"
        )
        final_review = str(reviewer.get("summary") or "未触发终审")
        if safety_reasons:
            final_review += " 安全闸门：" + "；".join(dict.fromkeys(safety_reasons))
        content = {
            "demo_mode": self.config.demo_mode,
            "candidate": candidate.model_dump(mode="json"),
            "signal": signal.model_dump(mode="json"),
            "agent_outputs": outputs,
            "risk_plan": risk_plan.__dict__,
            "safety_reasons": safety_reasons,
            "evidence_freshness": {
                "ttl_hours": evidence_ttl_hours,
                "latest_evidence_age_hours": (
                    round(latest_evidence_age, 2)
                    if latest_evidence_age is not None else None
                ),
            },
            "execution": {
                "paper_trading_only": True,
                "human_approval_required": True,
                "live_order_sent": False,
            },
        }
        return ResearchReport(
            pipeline_run_id=self._run_id,
            candidate_id=candidate.id,
            symbol=candidate.symbol,
            title=f"{candidate.company} · 产业研究",
            thesis=candidate.thesis,
            evidence_summary=evidence_summary,
            bull_case=bull_case,
            bear_case=list(dict.fromkeys(str(item) for item in bear_case)),
            falsifiers=list(dict.fromkeys(str(item) for item in falsifiers)),
            confirmation_date=candidate.confirmation_date,
            decision=decision,
            confidence=round(confidence, 1),
            entry_low=round(entry * 0.98, 3) if decision == DecisionLabel.BUY_CANDIDATE else None,
            entry_high=round(entry * 1.01, 3) if decision == DecisionLabel.BUY_CANDIDATE else None,
            stop_price=risk_plan.stop_price if decision == DecisionLabel.BUY_CANDIDATE else None,
            target_price=risk_plan.target_price if decision == DecisionLabel.BUY_CANDIDATE else None,
            position_pct=risk_plan.suggested_position_pct if decision == DecisionLabel.BUY_CANDIDATE else 0.0,
            risk_reward_ratio=risk_plan.risk_reward_ratio,
            final_review=final_review,
            content=content,
        )

    @staticmethod
    def _evidence_age_hours(published_at: datetime) -> float:
        value = published_at
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return max(0.0, (datetime.now() - value).total_seconds() / 3600.0)

    def _definition(self, order: int) -> AgentDefinition:
        for definition in self.definitions:
            if definition.order == order:
                return definition
        raise KeyError(order)

    def _definition_by_id(self, agent_id: str) -> AgentDefinition:
        for definition in self.definitions:
            if definition.id == agent_id:
                return definition
        raise KeyError(agent_id)

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise PipelineCancelled("用户取消了本次流程")

    def _emit(self, agent_id: str, agent_name: str, status: AgentStatus,
              message: str, progress: int) -> None:
        if not self._on_event:
            return
        try:
            self._on_event(PipelineEvent(
                pipeline_run_id=self._run_id,
                agent_id=agent_id,
                agent_name=agent_name,
                status=status,
                message=message,
                progress=progress,
            ))
        except Exception:
            logger.exception("pipeline event callback failed")
