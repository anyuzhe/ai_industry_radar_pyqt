from __future__ import annotations

from PyQt6.QtCore import QThread, Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QInputDialog, QMessageBox, QPushButton, QTabWidget,
    QTableWidget, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.worker import FunctionWorker
from app.ui.widgets import SectionCard, StatCard, configure_table, horizontal_cards, set_item


class PortfolioPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        self.capture_thread: QThread | None = None
        self.capture_worker: FunctionWorker | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        note = SectionCard(
            "模拟组合与影子组合",
            "模拟组合记录人工确认的研究决策；影子组合记录被过滤的标的，作为对照组检测“错杀”和系统过度保守。此页面不连接券商。",
        )
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.capture_button = QPushButton("刷新行情并生成复盘")
        self.capture_button.setProperty("class", "primary")
        self.capture_button.clicked.connect(self.capture_performance)
        buttons.addWidget(self.capture_button)
        update = QPushButton("手动更新选中价格")
        update.clicked.connect(self.update_price)
        buttons.addWidget(update)
        note.body.addLayout(buttons)
        layout.addWidget(note)

        self.value_card = StatCard("模拟盘市值")
        self.pnl_card = StatCard("模拟盘浮动盈亏")
        self.shadow_card = StatCard("影子组合超额诊断")
        self.positions_card = StatCard("持仓/影子标的")
        layout.addWidget(horizontal_cards([
            self.value_card, self.pnl_card, self.shadow_card, self.positions_card
        ]))

        self.tabs = QTabWidget()
        self.paper_table = self._make_table()
        self.shadow_table = self._make_table()
        self.tabs.addTab(self.paper_table, "模拟组合")
        self.tabs.addTab(self.shadow_table, "影子组合（对照组）")
        layout.addWidget(self.tabs, 1)
        self.refresh()

    @staticmethod
    def _make_table() -> QTableWidget:
        table = QTableWidget()
        configure_table(table, [
            "ID", "代码", "公司", "数量", "成本", "现价", "市值", "盈亏", "收益率",
            "基准收益", "超额", "最大回撤", "止损", "投资假设",
        ])
        return table

    def refresh(self) -> None:
        paper = self.context.db.list_positions("paper")
        shadow = self.context.db.list_positions("shadow")
        snapshots: dict[int, dict] = {}
        for item in self.context.db.list_position_snapshots():
            snapshots.setdefault(int(item["position_id"]), item)
        self._fill(self.paper_table, paper, snapshots)
        self._fill(self.shadow_table, shadow, snapshots)
        market_value = sum(float(item["market_value"]) for item in paper)
        pnl = sum(float(item["pnl"]) for item in paper)
        shadow_excess = [
            float(snapshots[int(item["id"])]["excess_return_pct"])
            for item in shadow if int(item["id"]) in snapshots
        ]
        shadow_return = (
            sum(shadow_excess) / len(shadow_excess) if shadow_excess else 0.0
        )
        self.value_card.set_value(f"¥{market_value:,.2f}", "仅本地账本")
        self.pnl_card.set_value(f"¥{pnl:+,.2f}", "不含手续费和税费")
        self.shadow_card.set_value(
            f"{shadow_return:+.2f}%",
            "相对基准均值" if shadow_excess else "尚未生成绩效快照",
        )
        self.positions_card.set_value(f"{len(paper)} / {len(shadow)}", "模拟盘 / 影子")

    @staticmethod
    def _fill(table: QTableWidget, rows: list[dict], snapshots: dict[int, dict]) -> None:
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            snapshot = snapshots.get(int(row["id"]))
            values = [
                row["id"], row["symbol"], row["company"], row["quantity"],
                f"{row['entry_price']:.3f}", f"{row['current_price']:.3f}",
                f"¥{row['market_value']:,.2f}", f"¥{row['pnl']:+,.2f}",
                f"{row['pnl_pct']:+.2f}%",
                f"{snapshot['benchmark_return_pct']:+.2f}%" if snapshot else "-",
                f"{snapshot['excess_return_pct']:+.2f}%" if snapshot else "-",
                f"{snapshot['drawdown_pct']:+.2f}%" if snapshot else "-",
                row["stop_price"] or "-", row["thesis"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 13 else None
                set_item(table, row_index, column, value, align)
        table.resizeColumnsToContents()
        table.setColumnWidth(13, 480)

    def capture_performance(self) -> None:
        if self.capture_thread is not None:
            return
        self.capture_button.setEnabled(False)
        self.capture_button.setText("复盘中…")
        self.capture_thread = QThread(self)
        self.capture_worker = FunctionWorker(self.context.performance.capture)
        self.capture_worker.moveToThread(self.capture_thread)
        self.capture_thread.started.connect(self.capture_worker.run)
        self.capture_worker.result.connect(self.on_capture_result)
        self.capture_worker.error.connect(self.on_capture_error)
        self.capture_worker.finished.connect(self.capture_thread.quit)
        self.capture_worker.finished.connect(self.capture_worker.deleteLater)
        self.capture_thread.finished.connect(self.finish_capture)
        self.capture_thread.finished.connect(self.capture_thread.deleteLater)
        self.capture_thread.start()

    def on_capture_result(self, result: dict[str, object]) -> None:
        self.refresh()
        errors = dict(result.get("errors") or {})
        message = (
            f"已更新 {result.get('captured', 0)} 个组合标的，"
            f"新增 {result.get('reviews_created', 0)} 个窗口复盘。"
        )
        if result.get("weight_proposal"):
            message += "\n已生成新的权重建议，等待人工审批。"
        if errors:
            message += "\n\n部分标的失败：\n" + "\n".join(
                f"{key}: {value}" for key, value in errors.items()
            )
        QMessageBox.information(self, "复盘完成", message)

    def on_capture_error(self, trace: str) -> None:
        QMessageBox.critical(
            self, "复盘失败", trace.splitlines()[-1] if trace else "未知错误"
        )

    def finish_capture(self) -> None:
        self.capture_button.setEnabled(True)
        self.capture_button.setText("刷新行情并生成复盘")
        self.capture_thread = None
        self.capture_worker = None

    def update_price(self) -> None:
        table = self.paper_table if self.tabs.currentIndex() == 0 else self.shadow_table
        items = table.selectedItems()
        if not items:
            QMessageBox.warning(self, "未选择", "请先选择一条持仓记录。")
            return
        row = items[0].row()
        position_id = int(table.item(row, 0).text())
        current = float(table.item(row, 5).text())
        price, ok = QInputDialog.getDouble(
            self, "更新现价", "现价", current, 0.001, 1_000_000, 3
        )
        if not ok:
            return
        self.context.db.update_position_price(position_id, price)
        self.refresh()
