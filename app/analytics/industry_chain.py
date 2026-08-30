from __future__ import annotations

from collections import defaultdict, deque
from typing import Any


class IndustryChainGraph:
    def __init__(self, chain_config: dict[str, Any]) -> None:
        self.config = chain_config
        self.nodes = {item["id"]: item for item in chain_config.get("nodes", [])}
        self.edges = [tuple(item) for item in chain_config.get("edges", [])]
        self.forward: dict[str, list[str]] = defaultdict(list)
        for left, right in self.edges:
            self.forward[left].append(right)

    def propagation_path(self, start_node: str) -> list[dict[str, Any]]:
        if start_node not in self.nodes:
            return []
        queue = deque([start_node])
        visited: set[str] = set()
        result: list[dict[str, Any]] = []
        while queue:
            node_id = queue.popleft()
            if node_id in visited:
                continue
            visited.add(node_id)
            result.append(dict(self.nodes[node_id]))
            queue.extend(self.forward.get(node_id, []))
        return result

    def confirmation_checklist(self) -> list[str]:
        return [str(item) for item in self.config.get("confirmation_fields", [])]
