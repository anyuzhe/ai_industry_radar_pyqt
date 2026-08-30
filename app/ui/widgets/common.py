from __future__ import annotations

from typing import Iterable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import COLORS


class StatCard(QFrame):
    def __init__(self, title: str, value: str = "—", subtitle: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setProperty("class", "card")
        self.setMinimumHeight(116)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        title_label = QLabel(title)
        title_label.setObjectName("Muted")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("MetricValue")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("Muted")
        self.subtitle_label.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)
        layout.addStretch(1)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self.value_label.setText(value)
        if subtitle is not None:
            self.subtitle_label.setText(subtitle)


class SectionCard(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setProperty("class", "card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(10)
        if title:
            title_label = QLabel(title)
            title_label.setObjectName("SectionTitle")
            self.body.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("Muted")
            subtitle_label.setWordWrap(True)
            self.body.addWidget(subtitle_label)


class ScoreBar(QWidget):
    def __init__(self, label: str, value: float = 0, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setMinimumWidth(92)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(True)
        layout.addWidget(self.label)
        layout.addWidget(self.bar, 1)
        self.set_value(value)

    def set_value(self, value: float) -> None:
        self.bar.setValue(int(round(value)))
        self.bar.setFormat(f"{value:.1f}")


class StatusChip(QLabel):
    PALETTE = {
        "完成": (COLORS["success"], "#123429"),
        "正常": (COLORS["success"], "#123429"),
        "买入候选": (COLORS["success"], "#123429"),
        "运行中": (COLORS["accent"], "#162A4A"),
        "观望": (COLORS["warning"], "#392C13"),
        "观察池": (COLORS["warning"], "#392C13"),
        "等待": (COLORS["muted"], "#202735"),
        "否决": (COLORS["danger"], "#3B1A20"),
        "失败": (COLORS["danger"], "#3B1A20"),
        "异常": (COLORS["danger"], "#3B1A20"),
        "跳过": (COLORS["muted"], "#202735"),
    }

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status(text)

    def set_status(self, text: str) -> None:
        self.setText(text)
        fg, bg = self.PALETTE.get(text, (COLORS["muted"], "#202735"))
        self.setStyleSheet(
            f"color:{fg}; background:{bg}; border:1px solid {fg}55; "
            "border-radius:7px; padding:3px 8px; font-size:11px; font-weight:700;"
        )


def configure_table(table: QTableWidget, headers: Iterable[str], stretch_last: bool = True) -> None:
    headers = list(headers)
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.setSortingEnabled(False)
    if stretch_last and headers:
        table.horizontalHeader().setStretchLastSection(True)
    table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)


def set_item(table: QTableWidget, row: int, column: int, value: object,
             align: Qt.AlignmentFlag | None = None, user_data: object | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem("" if value is None else str(value))
    if align is not None:
        item.setTextAlignment(align)
    if user_data is not None:
        item.setData(Qt.ItemDataRole.UserRole, user_data)
    table.setItem(row, column, item)
    return item


def horizontal_cards(widgets: list[QWidget]) -> QWidget:
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    for widget in widgets:
        layout.addWidget(widget, 1)
    return container
