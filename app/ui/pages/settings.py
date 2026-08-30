from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QFormLayout, QLabel, QPlainTextEdit, QTableWidget, QTabWidget,
    QVBoxLayout, QWidget,
)

from app.bootstrap import AppContext
from app.core.paths import PROJECT_ROOT
from app.llm.speed import resolve_model_speed
from app.ui.widgets import SectionCard, configure_table, set_item


class SettingsPage(QWidget):
    def __init__(self, context: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.context = context
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        note = SectionCard(
            "配置与安全边界",
            (
                "当前为 DEMO 合成数据；"
                if context.config.demo_mode
                else "当前为非 DEMO 真实数据模式；"
            )
            + "API 密钥仅存系统钥匙串，模型和数据源通过 YAML 路由。"
            "系统始终保留模拟盘、人工确认并禁用券商实盘执行。修改配置后重启应用。",
        )
        form = QFormLayout()
        form.addRow("项目目录", QLabel(str(PROJECT_ROOT)))
        form.addRow("数据库", QLabel(str(context.config.database_path)))
        form.addRow("模型配置", QLabel(str(PROJECT_ROOT / "config/models.yaml")))
        speed = resolve_model_speed(context.config.models)
        form.addRow(
            "模型速度",
            QLabel(
                f"{speed.name} · {speed.max_output_tokens} tokens · "
                f"{speed.reasoning_effort} 推理 · {speed.timeout_seconds:g}s 超时"
            ),
        )
        form.addRow("数据源配置", QLabel(str(PROJECT_ROOT / "config/data_sources.yaml")))
        form.addRow("环境变量模板", QLabel(str(PROJECT_ROOT / ".env.example")))
        note.body.addLayout(form)
        layout.addWidget(note)

        safety = SectionCard("不可绕过的默认设置")
        flags = [
            ("演示模式", context.config.demo_mode),
            ("仅模拟盘", bool(context.config.get("safety.paper_trading_only", True))),
            ("必须人工确认", bool(context.config.get("safety.require_human_approval", True))),
            ("券商实盘执行", bool(context.config.get("safety.broker_execution_enabled", False))),
            ("保存隐藏思维过程", bool(context.config.get("pipeline.save_chain_of_thought", False))),
        ]
        for label, checked in flags:
            checkbox = QCheckBox(label)
            checkbox.setChecked(checked)
            checkbox.setEnabled(False)
            safety.body.addWidget(checkbox)
        layout.addWidget(safety)

        detail_tabs = QTabWidget()
        route_card = SectionCard("模型路由")
        self.routes = QTableWidget()
        configure_table(self.routes, ["路由", "供应商", "模型", "回退路由"])
        route_card.body.addWidget(self.routes)
        detail_tabs.addTab(route_card, "模型路由")

        agent_card = SectionCard("24 Agent 岗位与预算上限")
        self.agents = QTableWidget()
        configure_table(self.agents, ["#", "Agent", "层级", "路由", "单次预算", "职责"])
        agent_card.body.addWidget(self.agents)
        detail_tabs.addTab(agent_card, "24 Agent 岗位")
        detail_tabs.setMinimumHeight(245)
        layout.addWidget(detail_tabs, 1)

        help_card = SectionCard("启用真实调用")
        help_text = QPlainTextEdit()
        help_text.setReadOnly(True)
        help_text.setMaximumHeight(180)
        help_text.setPlainText(
            "1. 使用 python scripts/manage_secrets.py status 检查系统钥匙串。\n"
            "2. 使用 manage_secrets.py set 命令交互式写入 API Key；"
            "不得把密钥写入 .env.local。\n"
            "3. 当前 active_route_profile=local_codex；以后只需切换为 "
            "cloud_api 即可恢复云端路由。\n"
            "4. 模型速度可在 config/models.yaml 的 speed.profile 切换 "
            "fast / balanced / thorough。\n"
            "5. config/default.yaml 控制 DEMO/真实数据模式；切换时必须使用独立数据库。\n"
            "6. 数据源在 config/data_sources.yaml 启用；当前 AKShare 已启用，"
            "真实源依赖 requirements-live.txt。"
        )
        help_card.body.addWidget(help_text)
        layout.addWidget(help_card)
        self.refresh()

    def refresh(self) -> None:
        routes = self.context.config.models.get("routes", {})
        self.routes.setRowCount(len(routes))
        for row_index, (name, item) in enumerate(routes.items()):
            values = [name, item.get("provider", ""), item.get("model", ""), item.get("fallback", "-")]
            for column, value in enumerate(values):
                set_item(self.routes, row_index, column, value, Qt.AlignmentFlag.AlignCenter)
        self.routes.resizeColumnsToContents()

        definitions = self.context.pipeline.definitions
        self.agents.setRowCount(len(definitions))
        for row_index, agent in enumerate(definitions):
            values = [
                agent.order, agent.name, agent.layer, agent.route,
                f"¥{agent.budget_cny:.2f}", agent.purpose,
            ]
            for column, value in enumerate(values):
                align = Qt.AlignmentFlag.AlignCenter if column < 5 else None
                set_item(self.agents, row_index, column, value, align)
        self.agents.resizeColumnsToContents()
        self.agents.setColumnWidth(5, 590)
