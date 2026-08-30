from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QThread, QTimer, Qt
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.pages import (
    AmbushPoolPage, BacktestPage, ConfirmationCalendarPage, DashboardPage,
    HealthPage, IndustryChainPage, LearningPage, PipelinePage, PortfolioPage,
    ReportsPage, SettingsPage, SignalsPage,
)
from app.ui.worker import FunctionWorker


class MainWindow(QMainWindow):
    NAV = [
        ("dashboard", "总览", "◫"),
        ("signals", "信号与证据", "⌁"),
        ("pipeline", "24 Agent 流水线", "▶"),
        ("ambush", "产业埋伏池", "◎"),
        ("industry", "产业传导链", "⌘"),
        ("reports", "研究报告", "▤"),
        ("backtest", "事件研究", "⌗"),
        ("portfolio", "模拟/影子组合", "◈"),
        ("calendar", "确认日历", "□"),
        ("learning", "复盘进化", "↻"),
        ("health", "健康与预算", "♥"),
        ("settings", "模型与设置", "⚙"),
    ]

    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        self.automatic_scan_thread: QThread | None = None
        self.automatic_scan_worker: FunctionWorker | None = None
        self._close_after_automatic_scan = False
        self.setWindowTitle(f"{context.config.get('app.name')} · PyQt")
        self.resize(1500, 940)
        self.setMinimumSize(1180, 760)
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(240)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 18, 14, 14)
        side_layout.setSpacing(4)
        brand = QLabel("AI 产业雷达")
        brand.setObjectName("Title")
        side_layout.addWidget(brand)
        subtitle = QLabel("上游研究 · 证据审计 · 模拟盘")
        subtitle.setObjectName("Muted")
        side_layout.addWidget(subtitle)
        if context.config.demo_mode:
            demo = QLabel("DEMO MODE · 合成数据")
            demo.setObjectName("DemoBadge")
            demo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            side_layout.addWidget(demo)
        side_layout.addSpacing(14)

        self.nav_buttons: dict[str, QPushButton] = {}
        self.page_index: dict[str, int] = {}
        self.page_titles: dict[str, str] = {}
        for key, title, icon in self.NAV:
            button = QPushButton(f"{icon}   {title}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda checked=False, page_key=key: self.show_page(page_key))
            side_layout.addWidget(button)
            self.nav_buttons[key] = button
            self.page_titles[key] = title
        side_layout.addStretch(1)
        safety = QLabel("实盘下单：禁用\n人工确认：必须\n隐藏思维过程：不保存")
        safety.setObjectName("Muted")
        safety.setStyleSheet("padding:10px; background:#0B111B; border:1px solid #263247; border-radius:8px;")
        side_layout.addWidget(safety)
        root_layout.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        header = QFrame()
        header.setObjectName("Header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 14, 22, 14)
        self.page_title = QLabel()
        self.page_title.setObjectName("PageTitle")
        header_layout.addWidget(self.page_title)
        header_layout.addStretch(1)
        self.next_scan = QLabel()
        self.next_scan.setObjectName("Muted")
        header_layout.addWidget(self.next_scan)
        self.clock = QLabel()
        self.clock.setMinimumWidth(135)
        self.clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self.clock)
        content_layout.addWidget(header)

        self.stack = QStackedWidget()
        self.pages = {
            "dashboard": DashboardPage(context),
            "signals": SignalsPage(context),
            "pipeline": PipelinePage(context),
            "ambush": AmbushPoolPage(context),
            "industry": IndustryChainPage(context),
            "reports": ReportsPage(context),
            "backtest": BacktestPage(context),
            "portfolio": PortfolioPage(context),
            "calendar": ConfirmationCalendarPage(context),
            "learning": LearningPage(context),
            "health": HealthPage(context),
            "settings": SettingsPage(context),
        }
        for key, page in self.pages.items():
            holder = QWidget()
            holder_layout = QVBoxLayout(holder)
            holder_layout.setContentsMargins(20, 18, 20, 18)
            holder_layout.addWidget(page)
            self.page_index[key] = self.stack.addWidget(holder)
        content_layout.addWidget(self.stack, 1)
        root_layout.addWidget(content, 1)

        dashboard = self.pages["dashboard"]
        signals = self.pages["signals"]
        pipeline = self.pages["pipeline"]
        dashboard.navigate_requested.connect(self.show_page)
        signals.data_changed.connect(self.refresh_all)
        pipeline.report_ready.connect(lambda _: self.refresh_all())

        data_mode = "DEMO 合成数据" if context.config.demo_mode else "真实数据"
        self.statusBar().showMessage(
            f"{data_mode} · 模拟盘 · 未连接券商 · 所有数据与模型调用均可审计"
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_clock)
        self.timer.start(1000)
        self.automatic_scan_timer = QTimer(self)
        self.automatic_scan_timer.timeout.connect(self.run_automatic_scan)
        if bool(context.config.get("pipeline.auto_schedule_enabled", True)):
            interval_seconds = max(
                5, int(context.config.get("pipeline.scheduler_poll_seconds", 30))
            )
            self.automatic_scan_timer.start(interval_seconds * 1000)
            QTimer.singleShot(1200, self.run_automatic_scan)
        self.update_clock()
        self.show_page("dashboard")

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.stack.setCurrentIndex(self.page_index[key])
        self.page_title.setText(self.page_titles[key])
        self.nav_buttons[key].setChecked(True)
        page = self.pages[key]
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def refresh_all(self) -> None:
        for page in self.pages.values():
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()

    def update_clock(self) -> None:
        self.clock.setText(datetime.now().strftime("%Y-%m-%d  %H:%M:%S"))
        slots = self.context.planner.next_slots()
        if slots:
            self.next_scan.setText(f"下一扫描：{slots[0].label} {slots[0].scheduled_at:%m-%d %H:%M}")

    def run_automatic_scan(self) -> None:
        if self.automatic_scan_thread is not None:
            return
        pipeline_page = self.pages.get("pipeline")
        if getattr(pipeline_page, "thread", None) is not None:
            return
        self.automatic_scan_thread = QThread(self)
        self.automatic_scan_worker = FunctionWorker(
            self.context.automatic_scans.run_due
        )
        self.automatic_scan_worker.moveToThread(self.automatic_scan_thread)
        self.automatic_scan_thread.started.connect(self.automatic_scan_worker.run)
        self.automatic_scan_worker.result.connect(self.on_automatic_scan_result)
        self.automatic_scan_worker.error.connect(self.on_automatic_scan_error)
        self.automatic_scan_worker.finished.connect(self.automatic_scan_thread.quit)
        self.automatic_scan_worker.finished.connect(
            self.automatic_scan_worker.deleteLater
        )
        self.automatic_scan_thread.finished.connect(self.finish_automatic_scan)
        self.automatic_scan_thread.finished.connect(
            self.automatic_scan_thread.deleteLater
        )
        self.automatic_scan_thread.start()

    def on_automatic_scan_result(self, result: object) -> None:
        slots = tuple(getattr(result, "slots", ()) or ())
        if not slots:
            return
        status = getattr(getattr(result, "status", None), "value", "完成")
        labels = "、".join(slot.context.slot_label for slot in slots)
        errors = tuple(getattr(result, "errors", ()) or ())
        suffix = f"，{len(errors)} 个错误已记录" if errors else ""
        self.statusBar().showMessage(
            f"自动扫描 {labels}：{status}{suffix}", 15000
        )
        self.refresh_all()

    def on_automatic_scan_error(self, trace: str) -> None:
        message = trace.splitlines()[-1] if trace else "未知错误"
        self.statusBar().showMessage(f"自动扫描失败：{message}", 15000)

    def finish_automatic_scan(self) -> None:
        self.automatic_scan_thread = None
        self.automatic_scan_worker = None

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API name
        self.automatic_scan_timer.stop()
        if (
            self.automatic_scan_thread is not None
            and self.automatic_scan_thread.isRunning()
        ):
            self.context.automatic_scans.cancel()
            if not self._close_after_automatic_scan:
                self._close_after_automatic_scan = True
                self.automatic_scan_thread.finished.connect(self.close)
            self.statusBar().showMessage("正在安全结束自动扫描…")
            event.ignore()
            return
        super().closeEvent(event)
