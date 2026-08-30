from __future__ import annotations

import html
import os
import re
from pathlib import Path

from app.core.config import AppConfig
from app.core.database import Database
from app.domain.models import ResearchReport


_MARKDOWN_INLINE_CONTROL = re.compile(r"([\\`*_{}\[\]()#!|:])")
_MARKDOWN_LIST_PREFIX = re.compile(r"^( {0,3})([-+:])(?=\s|$)")
_MARKDOWN_ORDERED_PREFIX = re.compile(r"^( {0,3}\d{1,9})([.)])(?=\s|$)")
_MARKDOWN_SETEXT = re.compile(r"^( {0,3})([=-])(?=[=-]*\s*$)")
_MARKDOWN_TILDE_FENCE = re.compile(r"^( {0,3})(~)(?=~~)")


def _safe_markdown(value: object) -> str:
    """Keep untrusted report text readable without letting it shape Markdown."""
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = html.escape(text, quote=False)
    protected: list[str] = []
    for line in text.split("\n"):
        leading_tab = line.startswith("\t")
        leading_code_spaces = line.startswith("    ")
        line = _MARKDOWN_INLINE_CONTROL.sub(r"\\\1", line)
        line = _MARKDOWN_LIST_PREFIX.sub(r"\1\\\2", line)
        line = _MARKDOWN_ORDERED_PREFIX.sub(r"\1\\\2", line)
        line = _MARKDOWN_SETEXT.sub(r"\1\\\2", line)
        line = _MARKDOWN_TILDE_FENCE.sub(r"\1\\\2", line)
        # Markdown treats four leading spaces or one tab as an executable-looking
        # code block.  Add the entity after escaping controls so its ``#`` stays
        # intact and renders whitespace without retaining structural meaning.
        if leading_tab:
            line = "&#9;" + line[1:]
        elif leading_code_spaces:
            line = "&#32;" + line[1:]
        protected.append(line)
    return "\n".join(protected)


class ReportExporter:
    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db
        self.export_dir = config.export_dir
        self.export_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_name(value: str) -> str:
        return re.sub(r"[^\w\-\u4e00-\u9fff]+", "_", value).strip("_")[:80]

    def export_report(self, report: ResearchReport) -> tuple[Path, Path]:
        stem = self._safe_name(f"{report.symbol}_{report.title}_{report.created_at:%Y%m%d_%H%M%S}")
        json_path = self.export_dir / f"{stem}.json"
        md_path = self.export_dir / f"{stem}.md"
        json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        agent_runs = self.db.list_agent_runs(report.pipeline_run_id)
        md = self._to_markdown(report, agent_runs)
        md_path.write_text(md, encoding="utf-8")
        if os.name != "nt":
            for path in (md_path, json_path):
                try:
                    path.chmod(0o600)
                except OSError:
                    pass
        return md_path, json_path

    @staticmethod
    def _to_markdown(report: ResearchReport, agent_runs: list[dict]) -> str:
        bull = "\n".join(
            f"- {_safe_markdown(item)}" for item in report.bull_case
        ) or "- 无"
        bear = "\n".join(
            f"- {_safe_markdown(item)}" for item in report.bear_case
        ) or "- 无"
        falsifiers = "\n".join(
            f"- {_safe_markdown(item)}" for item in report.falsifiers
        ) or "- 无"
        agents = "\n".join(
            f"### {_safe_markdown(item.get('agent_name'))} · "
            f"{_safe_markdown(item.get('status'))}\n\n"
            f"{_safe_markdown(item.get('summary'))}\n"
            for item in agent_runs
        )
        return f"""# {_safe_markdown(report.title)}（{_safe_markdown(report.symbol)}）

> 这是研究工作流输出，不构成投资建议；系统默认仅支持模拟盘与人工确认。

## 决策摘要

- 结论：**{_safe_markdown(report.decision)}**
- 置信度：{report.confidence:.1f}%
- 确认日期：{report.confirmation_date or '未设置'}
- 入场区间：{report.entry_low or '-'} ～ {report.entry_high or '-'}
- 止损：{report.stop_price or '-'}
- 目标：{report.target_price or '-'}
- 建议仓位上限：{report.position_pct:.2f}%
- 风险收益比：{report.risk_reward_ratio:.2f}

## 投资假设

{_safe_markdown(report.thesis)}

## 证据摘要

{_safe_markdown(report.evidence_summary)}

## 多头论据

{bull}

## 空头论据

{bear}

## 证伪条件

{falsifiers}

## 巴菲特终审

{_safe_markdown(report.final_review or '未触发或信息不足')}

## Agent 审计轨迹

{agents}
"""
