from __future__ import annotations

import html

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QSplitter, QTableWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.domain.models import PipelineEvent, ResearchReport
from app.ui.worker import PipelineWorker
from app.ui.widgets import SectionCard, StatusChip, configure_table, set_item


def _safe_text(value: object) -> str:
    """Render untrusted source/model values as text inside fixed UI HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _pipeline_event_html(event: PipelineEvent) -> str:
    return (
        f"<p><span style='color:#8D9AAF'>{event.timestamp:%H:%M:%S}</span>　"
        f"<b>{_safe_text(event.agent_name)}</b>　{_safe_text(event.status)}　"
        f"{_safe_text(event.message)}</p>"
    )


def _pipeline_report_html(report: ResearchReport) -> str:
    entry = (
        f"{report.entry_low:.3f}–{report.entry_high:.3f}"
        if report.entry_low is not None and report.entry_high is not None
        else "未给出"
    )
    stop_price = report.stop_price if report.stop_price is not None else "-"
    return (
        f"<h2>最终结论：{_safe_text(report.decision)}</h2>"
        f"<p><b>标的：</b>{_safe_text(report.title)}（{_safe_text(report.symbol)}）　"
        f"<b>置信度：</b>{report.confidence:.1f}%　"
        f"<b>风险收益比：</b>{report.risk_reward_ratio:.2f}</p>"
        f"<p><b>入场区间：</b>{entry}　<b>止损：</b>{_safe_text(stop_price)}　"
        f"<b>仓位上限：</b>{report.position_pct:.2f}%</p>"
        f"<p><b>证据：</b>{_safe_text(report.evidence_summary)}</p>"
        f"<p><b>终审：</b>{_safe_text(report.final_review)}</p>"
        "<p style='color:#F2B84B'>系统没有发送任何实盘订单；写入模拟组合仍需人工确认。</p>"
    )


class PipelinePage(QWidget):
    report_ready = pyqtSignal(object)

    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        self.thread: QThread | None = None
        self.worker: PipelineWorker | None = None
        self.row_by_agent: dict[str, int] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        control_card = SectionCard(
            "24 Agent 审计流水线",
            "情报委员会先决定是否值得付费深研；不通过时自动跳过昂贵层。所有输出只保存结构化结论和证据引用，不保存隐藏思维过程。",
        )
        controls = QHBoxLayout()
        controls.addWidget(QLabel("产业候选"))
        self.candidate_combo = QComboBox()
        self.candidate_combo.setMinimumWidth(420)
        controls.addWidget(self.candidate_combo, 1)
        self.run_button = QPushButton("开始完整深研")
        self.run_button.setProperty("class", "primary")
        self.run_button.clicked.connect(self.start_pipeline)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setProperty("class", "danger")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_pipeline)
        controls.addWidget(self.run_button)
        controls.addWidget(self.cancel_button)
        control_card.body.addLayout(controls)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("等待运行")
        control_card.body.addWidget(self.progress)
        layout.addWidget(control_card)

        splitter = QSplitter(Qt.Orientation.Vertical)
        table_card = SectionCard("执行轨迹")
        self.table = QTableWidget()
        configure_table(self.table, ["#", "Agent", "层级", "模型路由", "状态", "摘要"])
        table_card.body.addWidget(self.table)
        splitter.addWidget(table_card)

        result_card = SectionCard("决策与运行日志")
        self.result_view = QTextBrowser()
        self.result_view.setOpenLinks(False)
        self.result_view.setOpenExternalLinks(False)
        self.result_view.setMinimumHeight(210)
        result_card.body.addWidget(self.result_view)
        splitter.addWidget(result_card)
        splitter.setSizes([520, 230])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        current_id = self.candidate_combo.currentData()
        self.candidate_combo.blockSignals(True)
        self.candidate_combo.clear()
        for row in self.context.db.list_candidates():
            gates = sum(bool(item.get("passed")) for item in row.get("gates", []))
            self.candidate_combo.addItem(
                f"{row['company']} ({row['symbol']}) · {row['total_score']:.1f}分 · {gates}/3闸门 · {row['status']}",
                row["id"],
            )
        if current_id is not None:
            index = self.candidate_combo.findData(current_id)
            if index >= 0:
                self.candidate_combo.setCurrentIndex(index)
        self.candidate_combo.blockSignals(False)
        self._reset_agent_table()

    def _reset_agent_table(self) -> None:
        definitions = self.context.pipeline.definitions
        self.table.setRowCount(len(definitions))
        self.row_by_agent.clear()
        for row, definition in enumerate(definitions):
            self.row_by_agent[definition.id] = row
            set_item(self.table, row, 0, definition.order, Qt.AlignmentFlag.AlignCenter)
            set_item(self.table, row, 1, definition.name)
            set_item(self.table, row, 2, definition.layer)
            set_item(self.table, row, 3, definition.route, Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 4, StatusChip("等待"))
            set_item(self.table, row, 5, definition.purpose)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(5, 500)

    def start_pipeline(self) -> None:
        candidate_id = self.candidate_combo.currentData()
        if candidate_id is None:
            QMessageBox.warning(self, "没有候选", "请先在信号中心生成候选。")
            return
        self._reset_agent_table()
        self.result_view.setHtml(
            "<p><b>正在运行。</b>演示模式会调用确定性本地输出；启用真实模型后，将按路由自动调用并记录成本。</p>"
        )
        self.progress.setValue(0)
        self.progress.setFormat("准备上下文与K线图…")
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.thread = QThread(self)
        self.worker = PipelineWorker(self.context.pipeline, int(candidate_id))
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.event.connect(self.on_event)
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_error)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.on_finished)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    def cancel_pipeline(self) -> None:
        self.context.pipeline.cancel()
        self.cancel_button.setEnabled(False)
        self.progress.setFormat("正在取消…")

    def on_event(self, event: PipelineEvent) -> None:
        self.progress.setValue(event.progress)
        self.progress.setFormat(f"{event.progress}% · {event.agent_name} · {event.status}")
        row = self.row_by_agent.get(event.agent_id)
        if row is not None:
            chip = self.table.cellWidget(row, 4)
            if isinstance(chip, StatusChip):
                chip.set_status(str(event.status))
            item = self.table.item(row, 5)
            if item:
                item.setText(event.message)
        self.result_view.append(_pipeline_event_html(event))

    def on_result(self, report: ResearchReport) -> None:
        self.result_view.setHtml(_pipeline_report_html(report))
        self.progress.setValue(100)
        self.progress.setFormat(f"完成 · {report.decision}")
        self.report_ready.emit(report)

    def on_error(self, trace: str) -> None:
        self.result_view.setPlainText(trace)
        self.progress.setFormat("运行失败")
        QMessageBox.critical(self, "流水线失败", trace.splitlines()[-1] if trace else "未知错误")

    def on_finished(self) -> None:
        self.run_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.thread = None
        self.worker = None
