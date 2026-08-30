from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, StatCard, configure_table, horizontal_cards, set_item


class DashboardPage(QWidget):
    navigate_requested = pyqtSignal(str)

    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        hero = SectionCard("产业上游研究工作台", "热榜只负责提示拥挤，核心研究围绕产业传导、未来确认时刻、低位区与可证伪证据链。")
        hero_line = QHBoxLayout()
        self.mode_label = QLabel(
            "DEMO · 合成数据"
            if context.config.demo_mode
            else "LIVE DATA · 真实数据源"
        )
        self.mode_label.setObjectName("DemoBadge")
        hero_line.addWidget(self.mode_label)
        hero_line.addStretch(1)
        button = QPushButton("运行 24 Agent 深研")
        button.setProperty("class", "primary")
        button.clicked.connect(lambda: self.navigate_requested.emit("pipeline"))
        hero_line.addWidget(button)
        hero.body.addLayout(hero_line)
        layout.addWidget(hero)

        self.signal_card = StatCard("独立信号", "—", "当前数据库")
        self.candidate_card = StatCard("产业埋伏池", "—", "三道闸门评估")
        self.report_card = StatCard("深研报告", "—", "结构化审计结果")
        self.budget_card = StatCard("本月模型成本", "—", "预算状态")
        layout.addWidget(horizontal_cards([
            self.signal_card, self.candidate_card, self.report_card, self.budget_card
        ]))

        middle = QHBoxLayout()
        middle.setSpacing(12)
        signals_card = SectionCard("最新信号", "优先看来源独立性和拥挤度，而不是热度排名。")
        self.signals_table = QTableWidget()
        configure_table(self.signals_table, ["主题", "标的", "独立性", "拥挤度", "状态"])
        self.signals_table.setMinimumHeight(260)
        signals_card.body.addWidget(self.signals_table)
        middle.addWidget(signals_card, 3)

        candidates_card = SectionCard("高分候选", "确认时刻、未过热和120日低位三道闸门。")
        self.candidates_table = QTableWidget()
        configure_table(self.candidates_table, ["标的", "总分", "闸门", "确认日", "状态"])
        self.candidates_table.setMinimumHeight(260)
        candidates_card.body.addWidget(self.candidates_table)
        middle.addWidget(candidates_card, 3)
        layout.addLayout(middle)

        schedule_card = SectionCard(
            "自动三次扫描",
            "应用运行期间会在盘前、盘中和盘后自动触发，"
            "同一交易日和时段仅执行一次。",
        )
        self.schedule_label = QLabel()
        self.schedule_label.setWordWrap(True)
        schedule_card.body.addWidget(self.schedule_label)
        layout.addWidget(schedule_card)
        layout.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        signal_count = self.context.db.table_count("signals")
        candidate_count = self.context.db.table_count("candidates")
        report_count = self.context.db.table_count("reports")
        budget = self.context.health.budget_summary()
        priority_count = int((self.context.db.fetch_one(
            "SELECT COUNT(*) AS n FROM candidates WHERE status LIKE '产业埋伏池%'"
        ) or {"n": 0})["n"])
        signal_hint = (
            "含演示与本地导入"
            if self.context.config.demo_mode
            else "真实网络与本地导入"
        )
        self.signal_card.set_value(str(signal_count), signal_hint)
        self.candidate_card.set_value(str(priority_count), f"全部候选 {candidate_count}")
        self.report_card.set_value(str(report_count), "每份保留24 Agent轨迹")
        self.budget_card.set_value(f"¥{float(budget['spent']):.2f}", f"{budget['status']} / ¥{budget['budget']:.0f}")

        signals = self.context.db.list_signals(limit=6)
        self.signals_table.setRowCount(len(signals))
        for row_index, row in enumerate(signals):
            set_item(self.signals_table, row_index, 0, row["theme"])
            set_item(self.signals_table, row_index, 1, f"{row['company']}\n{row['symbol']}")
            set_item(self.signals_table, row_index, 2, f"{row['independence_score']:.1f}", Qt.AlignmentFlag.AlignCenter)
            set_item(self.signals_table, row_index, 3, f"{row['crowding_score']:.1f}", Qt.AlignmentFlag.AlignCenter)
            set_item(self.signals_table, row_index, 4, row["status"], Qt.AlignmentFlag.AlignCenter)
        self.signals_table.resizeColumnsToContents()

        candidates = self.context.db.list_candidates(limit=6)
        self.candidates_table.setRowCount(len(candidates))
        for row_index, row in enumerate(candidates):
            gates = sum(bool(item.get("passed")) for item in row.get("gates", []))
            set_item(self.candidates_table, row_index, 0, f"{row['company']}\n{row['symbol']}")
            set_item(self.candidates_table, row_index, 1, f"{row['total_score']:.1f}", Qt.AlignmentFlag.AlignCenter)
            set_item(self.candidates_table, row_index, 2, f"{gates}/3", Qt.AlignmentFlag.AlignCenter)
            set_item(self.candidates_table, row_index, 3, row["confirmation_date"], Qt.AlignmentFlag.AlignCenter)
            set_item(self.candidates_table, row_index, 4, row["status"])
        self.candidates_table.resizeColumnsToContents()

        slots = self.context.planner.next_slots()
        schedule_text = "　　".join(
            f"{slot.label}：{slot.scheduled_at:%m-%d %H:%M}" for slot in slots
        )
        latest = self.context.db.list_scheduled_scans(limit=1)
        if latest:
            row = latest[0]
            schedule_text += (
                f"\n最近执行：{str(row['scheduled_at'])[:16]} "
                f"{row['slot_name']} · {row['status']}"
            )
            if row.get("error"):
                schedule_text += f" · {row['error']}"
        self.schedule_label.setText(schedule_text)
