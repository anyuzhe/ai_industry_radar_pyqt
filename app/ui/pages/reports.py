from __future__ import annotations

import html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QSplitter,
    QTableWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.domain.models import DecisionLabel, PositionBook
from app.ui.widgets import SectionCard, configure_table, set_item


def _safe_text(value: object) -> str:
    """Render untrusted source/model values as text inside fixed UI HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _report_detail_html(report: object, runs: list[dict]) -> str:
    bull = "".join(f"<li>{_safe_text(item)}</li>" for item in report.bull_case)
    bear = "".join(f"<li>{_safe_text(item)}</li>" for item in report.bear_case)
    falsifiers = "".join(
        f"<li>{_safe_text(item)}</li>" for item in report.falsifiers
    )
    entry = (
        f"{report.entry_low:.3f}–{report.entry_high:.3f}"
        if report.entry_low is not None and report.entry_high is not None
        else "未给出"
    )
    trace = "".join(
        f"<details><summary><b>{_safe_text(item.get('agent_name'))}</b> · "
        f"{_safe_text(item.get('status'))} · {_safe_text(item.get('provider'))}/"
        f"{_safe_text(item.get('model'))}</summary>"
        f"<p>{_safe_text(item.get('summary'))}</p></details>"
        for item in runs
    )
    confirmation_date = report.confirmation_date or "-"
    stop_price = report.stop_price if report.stop_price is not None else "-"
    target_price = report.target_price if report.target_price is not None else "-"
    return (
        f"<h1>{_safe_text(report.title)}（{_safe_text(report.symbol)}）</h1>"
        "<p style='color:#F2B84B'>仅供研究。系统默认只支持模拟盘，任何加入组合动作均需人工确认。</p>"
        f"<h2>决策：{_safe_text(report.decision)}</h2>"
        f"<p><b>置信度：</b>{report.confidence:.1f}%　"
        f"<b>确认日：</b>{_safe_text(confirmation_date)}　"
        f"<b>风险收益比：</b>{report.risk_reward_ratio:.2f}</p>"
        f"<p><b>入场区间：</b>{entry}　<b>止损：</b>{_safe_text(stop_price)}　"
        f"<b>目标：</b>{_safe_text(target_price)}　"
        f"<b>仓位上限：</b>{report.position_pct:.2f}%</p>"
        f"<h3>投资假设</h3><p>{_safe_text(report.thesis)}</p>"
        f"<h3>证据摘要</h3><p>{_safe_text(report.evidence_summary)}</p>"
        f"<h3>多头论据</h3><ul>{bull}</ul>"
        f"<h3>空头与安全闸门</h3><ul>{bear}</ul>"
        f"<h3>证伪条件</h3><ul>{falsifiers}</ul>"
        f"<h3>巴菲特终审</h3><p>{_safe_text(report.final_review)}</p>"
        f"<h3>24 Agent 审计轨迹</h3>{trace}"
    )


class ReportsPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        self.current_report_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        title = QLabel("深度研究报告")
        title.setObjectName("SectionTitle")
        toolbar.addWidget(title)
        toolbar.addStretch(1)
        self.export_button = QPushButton("导出 Markdown + JSON")
        self.export_button.clicked.connect(self.export_current)
        self.paper_button = QPushButton("人工确认并加入模拟盘")
        self.paper_button.setProperty("class", "primary")
        self.paper_button.clicked.connect(self.add_to_paper)
        toolbar.addWidget(self.export_button)
        toolbar.addWidget(self.paper_button)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        list_card = SectionCard("报告列表")
        self.table = QTableWidget()
        configure_table(self.table, ["ID", "时间", "代码", "结论", "置信度", "标题"])
        self.table.itemSelectionChanged.connect(self.show_selected)
        list_card.body.addWidget(self.table)
        splitter.addWidget(list_card)

        detail_card = SectionCard("报告正文")
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        self.detail.setOpenExternalLinks(False)
        detail_card.body.addWidget(self.detail)
        splitter.addWidget(detail_card)
        splitter.setSizes([470, 780])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        rows = self.context.db.list_reports()
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = [
                row["id"], str(row["created_at"])[:16], row["symbol"], row["decision"],
                f"{row['confidence']:.1f}%", row["title"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 5 else None
                set_item(self.table, row_index, column, value, align)
        self.table.resizeColumnsToContents()
        if rows:
            self.table.selectRow(0)
        else:
            self.current_report_id = None
            self.detail.setHtml("<h3>尚无报告</h3><p>前往“24 Agent 流水线”运行一个产业候选。</p>")

    def show_selected(self) -> None:
        items = self.table.selectedItems()
        if not items:
            return
        report_id = int(self.table.item(items[0].row(), 0).text())
        report = self.context.db.get_report(report_id)
        if not report:
            return
        self.current_report_id = report_id
        runs = self.context.db.list_agent_runs(report.pipeline_run_id)
        self.detail.setHtml(_report_detail_html(report, runs))

    def export_current(self) -> None:
        if self.current_report_id is None:
            QMessageBox.warning(self, "没有报告", "请先选择一份报告。")
            return
        report = self.context.db.get_report(self.current_report_id)
        if not report:
            return
        try:
            md_path, json_path = self.context.exporter.export_report(report)
            QMessageBox.information(
                self, "导出完成", f"Markdown：{md_path}\nJSON：{json_path}"
            )
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))

    def add_to_paper(self) -> None:
        if self.current_report_id is None:
            QMessageBox.warning(self, "没有报告", "请先选择一份报告。")
            return
        report = self.context.db.get_report(self.current_report_id)
        if not report:
            return
        if report.decision != DecisionLabel.BUY_CANDIDATE:
            QMessageBox.warning(
                self, "安全闸门", f"当前结论是“{report.decision}”，不能从报告直接加入模拟盘。"
            )
            return
        default_price = (
            (report.entry_low + report.entry_high) / 2
            if report.entry_low is not None and report.entry_high is not None else 10.0
        )
        price, ok = QInputDialog.getDouble(
            self, "人工确认价格", "模拟成交价", default_price, 0.01, 1_000_000, 3
        )
        if not ok:
            return
        quantity, ok = QInputDialog.getInt(
            self, "人工确认数量", "模拟股数（A股通常100股一手）", 100, 100, 10_000_000, 100
        )
        if not ok:
            return
        answer = QMessageBox.question(
            self, "最终人工确认",
            f"确认把 {report.symbol} 以 ¥{price:.3f}、{quantity} 股写入模拟盘？\n不会发送券商订单。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.context.portfolio.add_from_report(
                report, quantity, price, human_confirmed=True, book=PositionBook.PAPER
            )
            QMessageBox.information(self, "已写入", "已加入本地模拟盘账本，未执行实盘交易。")
        except Exception as exc:
            QMessageBox.critical(self, "写入失败", str(exc))
