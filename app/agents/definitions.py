from __future__ import annotations

from app.core.config import AppConfig
from app.domain.models import AgentDefinition


def load_agent_definitions(config: AppConfig) -> list[AgentDefinition]:
    agents = [AgentDefinition(**item) for item in config.agents.get("agents", [])]
    agents.sort(key=lambda item: item.order)
    if len(agents) != 24:
        raise ValueError(f"系统要求24个Agent，当前配置为 {len(agents)} 个")
    ids = [agent.id for agent in agents]
    if len(set(ids)) != len(ids):
        raise ValueError("agents.yaml 中存在重复 Agent ID")
    return agents
