from __future__ import annotations

from collections import defaultdict

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, configure_table, set_item


class LearningPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        note = SectionCard(
            "复盘进化与反过拟合",
            "未入选后显著上涨记为“错过机会”，入选后显著跑输记为“误判”。权重调整必须保留版本，并在多个市场阶段回放，不能用单季度高胜率直接改规则。",
        )
        self.weight_summary = QLabel()
        self.weight_summary.setWordWrap(True)
        note.body.addWidget(self.weight_summary)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.activate_button = QPushButton("人工审批最新权重建议")
        self.activate_button.setProperty("class", "primary")
        self.activate_button.clicked.connect(self.activate_latest)
        actions.addWidget(self.activate_button)
        note.body.addLayout(actions)
        layout.addWidget(note)

        versions_card = SectionCard("权重版本", "建议不会自动生效；只有人工审批后才用于下一轮候选评分。")
        self.versions_table = QTableWidget()
        configure_table(self.versions_table, ["版本", "状态", "样本", "权重", "原因", "创建时间"])
        self.versions_table.setMaximumHeight(190)
        versions_card.body.addWidget(self.versions_table)
        layout.addWidget(versions_card)

        table_card = SectionCard("学习事件")
        self.table = QTableWidget()
        configure_table(self.table, [
            "时间", "类型", "代码", "主题", "标的收益", "基准收益", "超额", "权重键", "调整", "原因"
        ])
        table_card.body.addWidget(self.table)
        layout.addWidget(table_card, 1)
        self.refresh()

    def refresh(self) -> None:
        rows = self.context.db.list_learning_events()
        versions = self.context.db.list_weight_versions()
        self.versions_table.setRowCount(len(versions))
        for row_index, row in enumerate(versions):
            weights = "  ".join(
                f"{key}={float(value):.3f}" for key, value in row["weights"].items()
            )
            values = [
                f"v{row['version']}", row["status"], row["sample_count"], weights,
                row["reason"] or "-", str(row["created_at"])[:16],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 3 or column == 5 else None
                set_item(self.versions_table, row_index, column, value, align)
        self.versions_table.resizeColumnsToContents()
        self.versions_table.setColumnWidth(3, 430)
        self.versions_table.setColumnWidth(4, 360)
        self.activate_button.setEnabled(any(row["status"] == "proposed" for row in versions))
        totals: dict[str, float] = defaultdict(float)
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            excess = float(row["observed_return_pct"]) - float(row["benchmark_return_pct"])
            totals[str(row["weight_key"])] += float(row["weight_delta"])
            values = [
                str(row["created_at"])[:16], row["event_type"], row["symbol"], row["theme"],
                f"{row['observed_return_pct']:+.2f}%", f"{row['benchmark_return_pct']:+.2f}%",
                f"{excess:+.2f}%", row["weight_key"], f"{row['weight_delta']:+.3f}", row["reason"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 9 else None
                set_item(self.table, row_index, column, value, align)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(9, 520)
        active = next((row for row in versions if row["status"] == "active"), None)
        proposed = next((row for row in versions if row["status"] == "proposed"), None)
        if totals:
            version_text = (
                f"生效版本 v{active['version']}"
                if active else "当前使用配置基线"
            )
            if proposed:
                version_text += f"；待审批 v{proposed['version']}"
            self.weight_summary.setText(
                version_text + "。学习事件累计："
                + "　".join(f"{key} {value:+.3f}" for key, value in totals.items())
                + "。"
            )
        else:
            self.weight_summary.setText("暂无学习事件。")

    def activate_latest(self) -> None:
        answer = QMessageBox.question(
            self,
            "审批权重建议",
            "确认将最新建议设为生效版本，并按新权重重新评估候选？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            version = self.context.learning.activate_latest_proposal()
            self.context.signals.screen_all()
            self.refresh()
            QMessageBox.information(
                self, "已应用", f"权重版本 v{version['version']} 已生效。"
            )
        except Exception as exc:
            QMessageBox.critical(self, "应用失败", str(exc))
