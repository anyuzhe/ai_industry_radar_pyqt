from __future__ import annotations

from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem, QTextBrowser,
    QVBoxLayout, QWidget,
)

from app.analytics.industry_chain import IndustryChainGraph
from app.bootstrap import AppContext
from app.ui.widgets import SectionCard


class IndustryChainPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        control = SectionCard(
            "产业传导与确认时刻",
            "从需求起点逐层推导到订单、上游零部件/耗材和财报确认。每一条链都必须允许被证伪。",
        )
        row = QHBoxLayout()
        row.addWidget(QLabel("产业链模板"))
        self.combo = QComboBox()
        for key, item in context.config.chains.get("chains", {}).items():
            self.combo.addItem(item.get("name", key), key)
        self.combo.currentIndexChanged.connect(self.refresh)
        row.addWidget(self.combo, 1)
        control.body.addLayout(row)
        layout.addWidget(control)

        card = SectionCard("链路图（树形审计视图）")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["环节", "阶段", "领先天数", "确认要求"])
        self.tree.header().setStretchLastSection(True)
        card.body.addWidget(self.tree)
        layout.addWidget(card, 2)

        info = SectionCard("投资假设与验证清单")
        self.detail = QTextBrowser()
        info.body.addWidget(self.detail)
        layout.addWidget(info, 1)
        self.refresh()

    def refresh(self) -> None:
        key = self.combo.currentData()
        if not key:
            return
        config = self.context.config.chains.get("chains", {}).get(key, {})
        graph = IndustryChainGraph(config)
        self.tree.clear()
        incoming: dict[str, int] = {node_id: 0 for node_id in graph.nodes}
        for left, right in graph.edges:
            incoming[right] = incoming.get(right, 0) + 1
        roots = [node_id for node_id, count in incoming.items() if count == 0]
        if not roots:
            roots = list(graph.nodes)[:1]

        def add_node(node_id: str, parent: QTreeWidgetItem | None, visited: set[str]) -> None:
            if node_id in visited:
                return
            visited = {*visited, node_id}
            node = graph.nodes[node_id]
            item = QTreeWidgetItem([
                str(node.get("name", node_id)), str(node.get("stage", "")),
                str(node.get("lead_days", 0)), "等待对应证据",
            ])
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)
            for child in graph.forward.get(node_id, []):
                add_node(child, item, visited)

        for root in roots:
            add_node(root, None, set())
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        checklist = "".join(f"<li>{item}</li>" for item in graph.confirmation_checklist())
        self.detail.setHtml(
            f"<h2>{config.get('name', key)}</h2>"
            f"<p>{config.get('thesis', '')}</p>"
            f"<h3>确认清单</h3><ul>{checklist or '<li>在配置文件中补充确认字段</li>'}</ul>"
            "<p><b>证伪规则：</b>确认日未出现预期订单、合同负债、交付或盈利质量改善时，必须降低或删除投资假设，不能无限延期。</p>"
        )
