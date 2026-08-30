from __future__ import annotations

import html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QSplitter, QTableWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.ui.widgets import SectionCard, configure_table, set_item


def _safe_text(value: object) -> str:
    """Render untrusted source/model values as text inside fixed UI HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def _candidate_detail_html(candidate: object) -> str:
    gate_html = "".join(
        f"<li><b>{'通过' if gate.passed else '未通过'} · {_safe_text(gate.name)}</b>："
        f"{_safe_text(gate.value)}。{_safe_text(gate.reason)}</li>"
        for gate in candidate.gates
    )
    return (
        f"<h2>{_safe_text(candidate.company)}（{_safe_text(candidate.symbol)}）</h2>"
        f"<p><b>行业：</b>{_safe_text(candidate.industry)}　"
        f"<b>总分：</b>{candidate.total_score:.1f}　"
        f"<b>状态：</b>{_safe_text(candidate.status)}</p>"
        f"<p><b>投资假设：</b>{_safe_text(candidate.thesis)}</p>"
        f"<p><b>确认类型：</b>{_safe_text(candidate.confirmation_type)}　"
        f"<b>确认日期：</b>{_safe_text(candidate.confirmation_date)}</p>"
        f"<ul>{gate_html}</ul>"
        f"<p><b>证据质量：</b>{candidate.evidence_quality_score:.1f}　"
        f"<b>拥挤度：</b>{candidate.crowding_score:.1f}　"
        f"<b>财务拐点：</b>{candidate.financial_inflection_score:.1f}　"
        f"<b>产业链：</b>{candidate.industry_chain_score:.1f}</p>"
        "<p style='color:#F2B84B'>即使三闸门全部通过，也必须继续做证据审计、反证、风险预算和人工确认。</p>"
    )


class AmbushPoolPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        rule = SectionCard(
            "产业埋伏池 · 三道闸门",
            "① 确认时刻位于未来7–150天；② 主题尚未过热；③ 价格位于过去120日低位区。通过闸门只是进入研究池，不等于可以买。",
        )
        bars = QHBoxLayout()
        self.priority_label = QLabel()
        self.priority_label.setObjectName("SectionTitle")
        bars.addWidget(self.priority_label)
        bars.addStretch(1)
        rule.body.addLayout(bars)
        layout.addWidget(rule)

        splitter = QSplitter(Qt.Orientation.Vertical)
        table_card = SectionCard("候选池")
        self.table = QTableWidget()
        configure_table(self.table, [
            "ID", "公司/代码", "行业", "确认日", "闸门1", "闸门2", "闸门3",
            "价格分位", "热度", "产业链", "财务拐点", "总分", "状态"
        ])
        self.table.itemSelectionChanged.connect(self.show_selected)
        table_card.body.addWidget(self.table)
        splitter.addWidget(table_card)

        detail_card = SectionCard("候选解释")
        self.detail = QTextBrowser()
        self.detail.setOpenLinks(False)
        self.detail.setOpenExternalLinks(False)
        self.detail.setMinimumHeight(210)
        detail_card.body.addWidget(self.detail)
        splitter.addWidget(detail_card)
        splitter.setSizes([500, 230])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        rows = self.context.db.list_candidates()
        priority = sum(row["status"] == "产业埋伏池·优先" for row in rows)
        passed = sum(str(row["status"]).startswith("产业埋伏池") for row in rows)
        self.priority_label.setText(f"优先 {priority} 个 · 通过三闸门 {passed} 个 · 全部 {len(rows)} 个")
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            gates = row.get("gates", [])
            gate_values = ["✓" if index < len(gates) and gates[index].get("passed") else "×" for index in range(3)]
            values = [
                row["id"], f"{row['company']}\n{row['symbol']}", row["industry"],
                row["confirmation_date"], *gate_values,
                f"{row['price_percentile_120d']:.1f}%", f"{row['theme_heat']:.1f}",
                f"{row['industry_chain_score']:.1f}", f"{row['financial_inflection_score']:.1f}",
                f"{row['total_score']:.1f}", row["status"],
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column not in {1, 2, 12} else None
                set_item(self.table, row_index, column, value, align)
        self.table.resizeColumnsToContents()
        if rows:
            self.table.selectRow(0)

    def show_selected(self) -> None:
        selected = self.table.selectedItems()
        if not selected:
            return
        candidate_id = int(self.table.item(selected[0].row(), 0).text())
        candidate = self.context.db.get_candidate(candidate_id)
        if not candidate:
            return
        self.detail.setHtml(_candidate_detail_html(candidate))
