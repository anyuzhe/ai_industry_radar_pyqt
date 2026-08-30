from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QProgressBar, QPushButton, QSplitter, QTableWidget,
    QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, StatCard, configure_table, horizontal_cards, set_item


class HealthPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top = SectionCard(
            "数据健康、模型可用性与成本治理",
            "未启用的数据源不会主动访问网络；密钥只从环境变量或 .env.local 读取，不写入数据库。预算不足时应降级模型或停止付费深研，不能用“必须出手”强迫交易。",
        )
        row = QHBoxLayout()
        row.addStretch(1)
        refresh = QPushButton("刷新健康状态")
        refresh.clicked.connect(self.refresh_health)
        row.addWidget(refresh)
        top.body.addLayout(row)
        layout.addWidget(top)

        self.spent_card = StatCard("本月已用")
        self.budget_card = StatCard("月度预算")
        self.ready_card = StatCard("可用模型供应商")
        self.source_card = StatCard("启用数据源")
        layout.addWidget(horizontal_cards([
            self.spent_card, self.budget_card, self.ready_card, self.source_card
        ]))

        budget_card = SectionCard("预算使用率")
        self.budget_progress = QProgressBar()
        self.budget_progress.setRange(0, 100)
        budget_card.body.addWidget(self.budget_progress)
        layout.addWidget(budget_card)

        splitter = QSplitter(Qt.Orientation.Vertical)
        source_panel = SectionCard("数据源")
        self.sources = QTableWidget()
        configure_table(self.sources, ["数据源", "启用", "状态", "延迟", "今日记录", "质量", "最近成功", "错误"])
        source_panel.body.addWidget(self.sources)
        splitter.addWidget(source_panel)

        model_panel = SectionCard("模型供应商与接入状态")
        self.models = QTableWidget()
        configure_table(self.models, ["供应商", "类型", "启用", "Key", "Base URL", "就绪", "模型"])
        model_panel.body.addWidget(self.models)
        splitter.addWidget(model_panel)
        splitter.setSizes([310, 310])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh_health(self) -> None:
        self.context.health.refresh_sources()
        self.refresh()

    def refresh(self) -> None:
        budget = self.context.health.budget_summary()
        model_rows = self.context.llm.status_rows()
        source_rows = self.context.db.list_source_health()
        ready = sum(bool(row["ready"]) for row in model_rows)
        enabled_sources = sum(
            bool((self.context.config.sources.get("sources", {}).get(row["source_name"]) or {}).get("enabled", False))
            for row in source_rows
        )
        self.spent_card.set_value(f"¥{float(budget['spent']):.4f}", str(budget["status"]))
        self.budget_card.set_value(f"¥{float(budget['budget']):.0f}", "可在 default.yaml 修改")
        self.ready_card.set_value(str(ready), f"共 {len(model_rows)} 个供应商")
        self.source_card.set_value(str(enabled_sources), f"共登记 {len(source_rows)} 个")
        self.budget_progress.setValue(min(100, int(float(budget["pct"]))))
        self.budget_progress.setFormat(f"{float(budget['pct']):.2f}% · {budget['status']}")

        self.sources.setRowCount(len(source_rows))
        configured = self.context.config.sources.get("sources", {})
        for row_index, row in enumerate(source_rows):
            enabled = bool((configured.get(row["source_name"]) or {}).get("enabled", False))
            values = [
                row["source_name"], "是" if enabled else "否", row["status"],
                f"{row['latency_ms']} ms", row["records_today"], f"{row['quality_score']:.2f}",
                str(row["last_success_at"] or "-")[:19], row["last_error"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 7 else None
                set_item(self.sources, row_index, column, value, align)
        self.sources.resizeColumnsToContents()
        self.sources.setColumnWidth(7, 430)

        self.models.setRowCount(len(model_rows))
        for row_index, row in enumerate(model_rows):
            values = [
                row["provider"], row["type"], "是" if row["enabled"] else "否",
                "已设置" if row["key_present"] else "缺失",
                "已设置" if row["base_present"] else "缺失",
                "可用" if row["ready"] else "不可用", row["models"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 6 else None
                set_item(self.models, row_index, column, value, align)
        self.models.resizeColumnsToContents()
