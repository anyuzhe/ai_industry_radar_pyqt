from __future__ import annotations

from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from app.bootstrap import AppContext
from app.domain.models import BacktestResult
from app.ui.widgets import SectionCard, StatCard, horizontal_cards


class BacktestPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        control = SectionCard(
            "事件研究与反过拟合检查",
            "采用事件后下一交易日开盘入场，计入佣金、卖出印花税、双边滑点和最低佣金，并与基准比较。演示模式使用合成行情，只验证算法，不代表真实收益。",
        )
        row = QHBoxLayout()
        row.addWidget(QLabel("持有交易日"))
        self.days = QSpinBox()
        self.days.setRange(1, 120)
        self.days.setValue(10)
        row.addWidget(self.days)
        row.addStretch(1)
        run = QPushButton("运行演示事件研究")
        run.setProperty("class", "primary")
        run.clicked.connect(self.run_backtest)
        row.addWidget(run)
        control.body.addLayout(row)
        layout.addWidget(control)

        self.samples_card = StatCard("样本数")
        self.win_card = StatCard("相对基准胜率")
        self.excess_card = StatCard("平均超额")
        self.drawdown_card = StatCard("序列最大回撤")
        layout.addWidget(horizontal_cards([
            self.samples_card, self.win_card, self.excess_card, self.drawdown_card
        ]))

        chart_card = SectionCard("事件序列净值（演示）")
        self.figure = Figure(figsize=(10, 4), tight_layout=True)
        self.canvas = FigureCanvas(self.figure)
        chart_card.body.addWidget(self.canvas)
        self.note = QLabel("尚未运行。")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        chart_card.body.addWidget(self.note)
        layout.addWidget(chart_card, 1)
        self._load_last_or_run()

    def _load_last_or_run(self) -> None:
        rows = self.context.db.list_backtests()
        if rows:
            self.show_result(BacktestResult(**rows[0]["result"]))
        elif self.context.config.demo_mode:
            self.run_backtest(show_message=False)
        else:
            self.note.setText(
                "非 DEMO 模式不会自动运行 Mock 回测。"
                "如需验证引擎，可明确点击“运行演示事件研究”。"
            )

    def run_backtest(self, checked: bool = False, show_message: bool = True) -> None:
        del checked
        try:
            result = self.context.backtests.run_demo(holding_days=self.days.value())
            self.show_result(result)
            if show_message:
                QMessageBox.information(
                    self, "运行完成", "事件研究已完成。当前是合成数据结果，不可用于判断真实策略收益。"
                )
        except Exception as exc:
            QMessageBox.critical(self, "回测失败", str(exc))

    def show_result(self, result: BacktestResult) -> None:
        self.samples_card.set_value(str(result.samples), f"持有 {result.holding_days} 个交易日")
        self.win_card.set_value(f"{result.win_rate_vs_benchmark:.1f}%", "超额收益大于0的比例")
        self.excess_card.set_value(f"{result.mean_excess_pct:+.2f}%", f"中位数 {result.median_excess_pct:+.2f}%")
        self.drawdown_card.set_value(f"{result.max_drawdown_pct:.2f}%", "按事件顺序复利，仅作诊断")
        self.figure.clear()
        axis = self.figure.add_subplot(111)
        axis.plot(range(1, len(result.equity_curve) + 1), result.equity_curve, label="策略事件序列")
        axis.plot(range(1, len(result.benchmark_curve) + 1), result.benchmark_curve, label="基准事件序列")
        axis.set_xlabel("Event number")
        axis.set_ylabel("Cumulative value")
        axis.grid(alpha=0.2)
        axis.legend()
        self.canvas.draw_idle()
        self.note.setText("\n".join(f"• {item}" for item in result.notes))
