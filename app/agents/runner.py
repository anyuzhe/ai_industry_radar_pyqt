from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable

from app.agents.prompts import GENERIC_SCHEMA, build_system_prompt, build_user_prompt
from app.core.config import AppConfig
from app.core.database import Database
from app.domain.models import (
    AgentDefinition,
    AgentRun,
    AgentStatus,
    LLMMessage,
    LLMRequest,
)
from app.llm.registry import LLMRegistry
from app.llm.speed import resolve_model_speed


logger = logging.getLogger(__name__)


class AgentRunner:
    def __init__(self, config: AppConfig, db: Database, llm: LLMRegistry) -> None:
        self.config = config
        self.db = db
        self.llm = llm

    def run(
        self,
        definition: AgentDefinition,
        pipeline_run_id: str,
        context: dict[str, Any],
        on_status: Callable[[AgentRun], None] | None = None,
    ) -> AgentRun:
        started = datetime.now()
        route = definition.route
        run = AgentRun(
            pipeline_run_id=pipeline_run_id,
            agent_id=definition.id,
            agent_name=definition.name,
            layer=definition.layer,
            status=AgentStatus.RUNNING,
            route=route,
            started_at=started,
        )
        self.db.save_agent_run(run)
        if on_status:
            on_status(run)
        request_context = {
            **context,
            "agent": definition.model_dump(),
            "safety": self.config.data.get("safety", {}),
            "monthly_budget_cny": self.config.get("budget.monthly_cny", 1500),
        }
        speed = resolve_model_speed(self.config.models)
        response_schema = GENERIC_SCHEMA
        if definition.id == "intelligence_director":
            response_schema = {
                **GENERIC_SCHEMA,
                "properties": {
                    **GENERIC_SCHEMA["properties"],
                    "admitted": {"type": "boolean"},
                },
                "required": [*GENERIC_SCHEMA["required"], "admitted"],
            }
        elif definition.id == "buffett_reviewer":
            response_schema = {
                **GENERIC_SCHEMA,
                "properties": {
                    **GENERIC_SCHEMA["properties"],
                    "approved": {"type": "boolean"},
                },
                "required": [*GENERIC_SCHEMA["required"], "approved"],
            }
        request = LLMRequest(
            system_prompt=build_system_prompt(definition),
            messages=[LLMMessage(role="user", content=build_user_prompt(request_context),
                                 image_path=context.get("chart_path") if "chart" in definition.requires else None)],
            response_schema=response_schema,
            temperature=0.15,
            max_output_tokens=speed.max_output_tokens,
            metadata={
                "agent_id": definition.id,
                "signal": context.get("signal", {}),
                "candidate": context.get("candidate", {}),
                "monthly_budget_cny": self.config.get("budget.monthly_cny", 1500),
                "enable_web_search": "web_search" in definition.requires,
                "requires": list(definition.requires),
                "model_speed_profile": speed.name,
                "reasoning_effort": speed.reasoning_effort,
            },
        )
        force_demo = self.config.demo_mode and not bool(
            self.config.get("pipeline.use_llm_in_demo", False)
        )
        try:
            response = self.llm.generate(route, request, force_demo=force_demo)
            ended = datetime.now()
            output = response.json_data
            self._validate_structured_output(output, response_schema)
            summary = str(output.get("summary") or response.text[:300] or "已完成")
            run = run.model_copy(update={
                "status": AgentStatus.SUCCESS,
                "provider": response.provider,
                "model": response.model,
                "ended_at": ended,
                "latency_ms": response.latency_ms,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "cost_cny": response.cost_cny,
                "summary": summary,
                "output": output,
            })
            self.db.add_budget_item(
                occurred_at=ended,
                category="agent_call",
                provider=response.provider,
                model=response.model,
                agent_id=definition.id,
                pipeline_run_id=pipeline_run_id,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                cost_cny=response.cost_cny,
                note="fallback" if response.raw.get("fallback") else "",
            )
        except Exception as exc:
            logger.exception("Agent %s failed", definition.id)
            run = run.model_copy(update={
                "status": AgentStatus.FAILED,
                "ended_at": datetime.now(),
                "summary": "Agent执行失败",
                "error": str(exc),
            })
        self.db.save_agent_run(run)
        if on_status:
            on_status(run)
        return run

    @staticmethod
    def _validate_structured_output(
        output: dict[str, Any], schema: dict[str, Any]
    ) -> None:
        if not isinstance(output, dict) or not output:
            raise ValueError("模型未返回可验证的结构化 JSON 对象")
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in output:
                raise ValueError(f"模型结构化输出缺少必填字段：{name}")
            expected = (properties.get(name) or {}).get("type")
            value = output[name]
            valid = {
                "string": lambda: isinstance(value, str),
                "array": lambda: isinstance(value, list),
                "object": lambda: isinstance(value, dict),
                "boolean": lambda: isinstance(value, bool),
                "number": lambda: (
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                ),
            }.get(expected, lambda: True)()
            if not valid:
                raise ValueError(
                    f"模型结构化输出字段类型错误：{name} 应为 {expected}"
                )
        confidence = output.get("confidence")
        if isinstance(confidence, (int, float)) and not 0 <= confidence <= 100:
            raise ValueError("模型结构化输出 confidence 必须在 0 到 100 之间")

    def skipped(self, definition: AgentDefinition, pipeline_run_id: str, reason: str) -> AgentRun:
        now = datetime.now()
        run = AgentRun(
            pipeline_run_id=pipeline_run_id,
            agent_id=definition.id,
            agent_name=definition.name,
            layer=definition.layer,
            status=AgentStatus.SKIPPED,
            route=definition.route,
            started_at=now,
            ended_at=now,
            summary=reason,
            output={"summary": reason, "skipped": True},
        )
        self.db.save_agent_run(run)
        return run
