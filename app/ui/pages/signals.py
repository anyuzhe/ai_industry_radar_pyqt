from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSplitter,
    QTableWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, configure_table, set_item
from app.ui.worker import FunctionWorker


def _safe_text(value: object) -> str:
    return escape(str(value), quote=True)


def _safe_link(url: str) -> str:
    value = str(url or "").strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "无可验证外部链接"
    safe = _safe_text(value)
    return f'<a href="{safe}">{safe}</a>'


class SignalsPage(QWidget):
    data_changed = pyqtSignal()

    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        self.scan_thread: QThread | None = None
        self.scan_worker: FunctionWorker | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        title = QLabel("信号与证据中心")
        title.setObjectName("SectionTitle")
        toolbar.addWidget(title)
        toolbar.addStretch(1)
        self.scan_button = QPushButton("扫描已启用数据源")
        self.scan_button.setProperty("class", "primary")
        self.scan_button.clicked.connect(self.scan_enabled_sources)
        import_button = QPushButton("导入 CSV / JSON")
        import_button.clicked.connect(self.import_file)
        score_button = QPushButton("重新评分")
        score_button.clicked.connect(self.rescore)
        self.reset_button = QPushButton("重置演示数据")
        self.reset_button.setProperty("class", "danger")
        self.reset_button.setEnabled(context.config.demo_mode)
        if not context.config.demo_mode:
            self.reset_button.setToolTip("非 DEMO 模式禁止删除真实信号并写入演示数据")
        self.reset_button.clicked.connect(self.reset_demo)
        toolbar.addWidget(self.scan_button)
        toolbar.addWidget(import_button)
        toolbar.addWidget(score_button)
        toolbar.addWidget(self.reset_button)
        layout.addLayout(toolbar)

        note = SectionCard("这里不做“热搜选股”", "热榜、微博、短视频和社区声量进入系统后，首先被转换为主题年龄、来源集中度和同源转载风险。只有独立来源和官方证据足够，才允许进入深研。")
        layout.addWidget(note)

        splitter = QSplitter(Qt.Orientation.Vertical)
        table_card = SectionCard("全部信号")
        self.table = QTableWidget()
        configure_table(self.table, [
            "ID", "捕获时间", "主题", "标题", "代码", "证据", "独立性", "热度", "拥挤度", "状态"
        ])
        self.table.itemSelectionChanged.connect(self.show_selected)
        table_card.body.addWidget(self.table)
        splitter.addWidget(table_card)

        detail_card = SectionCard("证据链详情")
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setMinimumHeight(200)
        detail_card.body.addWidget(self.detail)
        splitter.addWidget(detail_card)
        splitter.setSizes([470, 240])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        rows = self.context.db.list_signals()
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = [
                row["id"], str(row["captured_at"])[:16], row["theme"], row["title"],
                row["symbol"], row["source_count"], f"{row['independence_score']:.1f}",
                f"{row['heat_score']:.1f}", f"{row['crowding_score']:.1f}", row["status"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column in {0, 5, 6, 7, 8, 9} else None
                set_item(self.table, row_index, column, value, align, row["id"] if column == 0 else None)
        self.table.resizeColumnsToContents()
        if rows:
            self.table.selectRow(0)
        else:
            self.detail.setHtml("<p>暂无信号。</p>")

    def show_selected(self) -> None:
        items = self.table.selectedItems()
        if not items:
            return
        row = items[0].row()
        id_item = self.table.item(row, 0)
        signal_id = int(id_item.text())
        signal = self.context.db.get_signal(signal_id)
        if not signal:
            return
        evidence_blocks = []
        for index, evidence in enumerate(signal.evidence, start=1):
            badge = "官方" if evidence.official else str(evidence.source_kind)
            link = _safe_link(evidence.url)
            evidence_blocks.append(
                f"<h4>{index}. {_safe_text(evidence.title)}</h4>"
                f"<p><b>来源：</b>{_safe_text(evidence.source_name)}　"
                f"<b>类型：</b>{_safe_text(badge)}　"
                f"<b>独立组：</b>{_safe_text(evidence.independent_group or '-')}　"
                f"<b>质量：</b>{evidence.quality_score:.2f}</p>"
                f"<p>{_safe_text(evidence.excerpt or '无摘录')}</p><p>{link}</p>"
            )
        self.detail.setHtml(
            f"<h2>{_safe_text(signal.title)}</h2><p>{_safe_text(signal.summary)}</p>"
            f"<p><b>主题：</b>{_safe_text(signal.theme)}　"
            f"<b>主题年龄：</b>{signal.theme_age_days} 天　"
            f"<b>拥挤度：</b>{signal.crowding_score:.1f}　"
            f"<b>来源独立性：</b>{signal.independence_score:.1f}</p>"
            + "<hr>".join(evidence_blocks)
        )

    def scan_enabled_sources(self) -> None:
        if self.scan_thread is not None:
            return
        enabled = self.context.data_sources.enabled_ingest_sources()
        if not enabled:
            QMessageBox.information(
                self,
                "没有网络数据源",
                "请先在 config/data_sources.yaml 启用 AKShare、Finnhub、NewsNow 或 RSS，"
                "并配置相应依赖与凭据。",
            )
            return
        self.scan_button.setEnabled(False)
        self.scan_button.setText("扫描中…")
        self.scan_thread = QThread(self)
        self.scan_worker = FunctionWorker(self.context.signals.ingest_enabled_sources)
        self.scan_worker.moveToThread(self.scan_thread)
        self.scan_thread.started.connect(self.scan_worker.run)
        self.scan_worker.result.connect(self.on_scan_result)
        self.scan_worker.error.connect(self.on_scan_error)
        self.scan_worker.finished.connect(self.scan_thread.quit)
        self.scan_worker.finished.connect(self.scan_worker.deleteLater)
        self.scan_thread.finished.connect(self.finish_scan)
        self.scan_thread.finished.connect(self.scan_thread.deleteLater)
        self.scan_thread.start()

    def on_scan_result(self, result: dict[str, object]) -> None:
        self.refresh()
        self.data_changed.emit()
        errors = result.get("errors") or {}
        error_text = "\n".join(
            f"{name}: {value}" for name, value in dict(errors).items()
        )
        message = (
            f"新增 {result.get('inserted', 0)} 条，跳过重复 "
            f"{result.get('skipped_duplicates', 0)} 条，"
            f"已启用网络源 {result.get('enabled_sources', 0)} 个。"
        )
        if error_text:
            message += "\n\n部分数据源失败：\n" + error_text
        QMessageBox.information(self, "扫描完成", message)

    def on_scan_error(self, trace: str) -> None:
        QMessageBox.critical(
            self, "扫描失败", trace.splitlines()[-1] if trace else "未知错误"
        )

    def finish_scan(self) -> None:
        self.scan_button.setEnabled(True)
        self.scan_button.setText("扫描已启用数据源")
        self.scan_thread = None
        self.scan_worker = None

    def import_file(self) -> None:
        path_value, _ = QFileDialog.getOpenFileName(
            self, "导入信号", "", "结构化信号 (*.csv *.json *.jsonl)"
        )
        if not path_value:
            return
        try:
            source = self.context.data_sources.get("local_import")
            signals = source.import_signals(Path(path_value))
            outcome = self.context.signals.ingest_signals(signals)
            QMessageBox.information(
                self,
                "导入完成",
                f"读取 {len(signals)} 条；新增主题 {outcome['inserted_signals']} 个，"
                f"合并主题 {outcome['merged_signals']} 个，新增证据 "
                f"{outcome['inserted_evidence']} 条。",
            )
            self.refresh()
            self.data_changed.emit()
        except Exception as exc:
            QMessageBox.critical(self, "导入失败", str(exc))

    def rescore(self) -> None:
        try:
            count = len(self.context.signals.screen_all())
            self.refresh()
            self.data_changed.emit()
            QMessageBox.information(self, "评分完成", f"已评估 {count} 个候选。")
        except Exception as exc:
            QMessageBox.critical(self, "评分失败", str(exc))

    def reset_demo(self) -> None:
        answer = QMessageBox.question(
            self, "重置演示数据", "将删除当前信号、候选和确认日，并重新生成演示数据。继续吗？"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.context.signals.ingest_demo(reset=True)
        self.refresh()
        self.data_changed.emit()
