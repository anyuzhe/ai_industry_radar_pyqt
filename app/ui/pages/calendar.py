from __future__ import annotations

from datetime import date

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QInputDialog, QMessageBox, QPushButton, QTableWidget,
    QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, configure_table, set_item


class ConfirmationCalendarPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        card = SectionCard(
            "确认时刻日历",
            "把招标、开标、产能爬坡、订单、合同负债和财报日期写入日历。到期必须验证或证伪，不能为了保留故事而无限延期。",
        )
        row = QHBoxLayout()
        row.addStretch(1)
        confirm = QPushButton("标记已验证")
        confirm.clicked.connect(lambda: self.update_selected("已验证"))
        falsify = QPushButton("标记已证伪")
        falsify.setProperty("class", "danger")
        falsify.clicked.connect(lambda: self.update_selected("已证伪"))
        row.addWidget(confirm)
        row.addWidget(falsify)
        card.body.addLayout(row)
        layout.addWidget(card)

        self.table = QTableWidget()
        configure_table(self.table, [
            "ID", "到期日", "剩余天数", "代码", "确认事项", "所需证据", "状态", "验证结果"
        ])
        layout.addWidget(self.table, 1)
        self.refresh()

    def refresh(self) -> None:
        rows = self.context.db.list_confirmations()
        self.table.setRowCount(len(rows))
        today = date.today()
        for row_index, row in enumerate(rows):
            due = date.fromisoformat(str(row["due_date"])[:10])
            days = (due - today).days
            values = [
                row["id"], row["due_date"], days, row["symbol"], row["title"],
                row["evidence_required"], row["status"], row["result"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column in {0, 1, 2, 3, 6} else None
                set_item(self.table, row_index, column, value, align)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(5, 430)
        self.table.setColumnWidth(7, 350)

    def update_selected(self, status: str) -> None:
        items = self.table.selectedItems()
        if not items:
            QMessageBox.warning(self, "未选择", "请先选择一个确认事项。")
            return
        item_id = int(self.table.item(items[0].row(), 0).text())
        result, ok = QInputDialog.getMultiLineText(
            self, f"{status}", "记录证据、来源和结论（不要只写主观判断）"
        )
        if not ok:
            return
        self.context.db.update_confirmation(item_id, status, result.strip())
        self.refresh()
