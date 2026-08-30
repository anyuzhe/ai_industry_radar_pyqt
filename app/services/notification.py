from __future__ import annotations

import os

import httpx

from app.domain.models import ResearchReport


class FeishuNotifier:
    def __init__(self, webhook_url: str | None = None) -> None:
        self.webhook_url = webhook_url or os.getenv("FEISHU_WEBHOOK_URL", "")

    def send_report_summary(self, report: ResearchReport) -> None:
        if not self.webhook_url:
            raise ValueError("未设置 FEISHU_WEBHOOK_URL")
        text = (
            f"AI产业雷达：{report.title} ({report.symbol})\n"
            f"结论：{report.decision}\n"
            f"置信度：{report.confidence:.1f}%\n"
            f"确认日：{report.confirmation_date or '未设置'}\n"
            "仅供研究，必须人工确认；系统未执行任何实盘交易。"
        )
        with httpx.Client(timeout=20) as client:
            response = client.post(self.webhook_url, json={"msg_type": "text", "content": {"text": text}})
            response.raise_for_status()
