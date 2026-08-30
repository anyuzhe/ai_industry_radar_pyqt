from __future__ import annotations

import os
from datetime import date, datetime

from app.domain.models import (
    AgentStatus,
    AmbushGate,
    Candidate,
    PipelineEvent,
    ResearchReport,
)
from app.services.report_export import ReportExporter, _safe_markdown
from app.ui.pages.ambush import _candidate_detail_html
from app.ui.pages.pipeline import _pipeline_event_html, _pipeline_report_html
from app.ui.pages.reports import _report_detail_html


UNTRUSTED_HTML = "<a href='https://evil.invalid'><img src=x>伪造结论</a>"


def _report() -> ResearchReport:
    return ResearchReport(
        pipeline_run_id="run-safe-render",
        symbol=UNTRUSTED_HTML,
        title=UNTRUSTED_HTML,
        thesis=UNTRUSTED_HTML,
        evidence_summary=UNTRUSTED_HTML,
        bull_case=[UNTRUSTED_HTML],
        bear_case=[UNTRUSTED_HTML],
        falsifiers=[UNTRUSTED_HTML],
        confidence=50,
        risk_reward_ratio=2,
        final_review=UNTRUSTED_HTML,
    )


def test_candidate_detail_escapes_every_untrusted_text_field() -> None:
    candidate = Candidate(
        symbol=UNTRUSTED_HTML,
        company=UNTRUSTED_HTML,
        industry=UNTRUSTED_HTML,
        thesis=UNTRUSTED_HTML,
        confirmation_date=date(2026, 9, 1),
        confirmation_type=UNTRUSTED_HTML,
        price_percentile_120d=20,
        theme_heat=10,
        financial_inflection_score=50,
        industry_chain_score=60,
        evidence_quality_score=70,
        crowding_score=10,
        status=UNTRUSTED_HTML,
        gates=[
            AmbushGate(
                name=UNTRUSTED_HTML,
                passed=True,
                value=UNTRUSTED_HTML,
                reason=UNTRUSTED_HTML,
            )
        ],
    )

    rendered = _candidate_detail_html(candidate)

    assert UNTRUSTED_HTML not in rendered
    assert "<a href=" not in rendered
    assert "<img src=" not in rendered
    assert "&lt;a href=&#x27;https://evil.invalid&#x27;&gt;" in rendered


def test_report_and_pipeline_html_escape_model_and_source_values() -> None:
    report = _report()
    runs = [{
        "agent_name": UNTRUSTED_HTML,
        "status": UNTRUSTED_HTML,
        "provider": UNTRUSTED_HTML,
        "model": UNTRUSTED_HTML,
        "summary": UNTRUSTED_HTML,
    }]
    event = PipelineEvent(
        pipeline_run_id="run-safe-render",
        agent_id="agent",
        agent_name=UNTRUSTED_HTML,
        status=AgentStatus.SUCCESS,
        message=UNTRUSTED_HTML,
        progress=50,
        timestamp=datetime(2026, 8, 30, 12, 0),
    )

    rendered_values = (
        _report_detail_html(report, runs),
        _pipeline_event_html(event),
        _pipeline_report_html(report),
    )

    for rendered in rendered_values:
        assert UNTRUSTED_HTML not in rendered
        assert "<a href=" not in rendered
        assert "<img src=" not in rendered
        assert "&lt;a href=&#x27;https://evil.invalid&#x27;&gt;" in rendered


def test_rich_text_views_disable_all_link_navigation(app_context) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    from app.ui.pages.ambush import AmbushPoolPage
    from app.ui.pages.pipeline import PipelinePage
    from app.ui.pages.reports import ReportsPage

    _application = QApplication.instance() or QApplication([])
    pages = (
        AmbushPoolPage(app_context),
        ReportsPage(app_context),
        PipelinePage(app_context),
    )

    for view in (pages[0].detail, pages[1].detail, pages[2].result_view):
        assert view.openLinks() is False
        assert view.openExternalLinks() is False

    for page in pages:
        page.close()


def test_safe_markdown_neutralizes_html_links_cr_and_line_structures() -> None:
    payload = (
        "普通首行\r\n"
        "# 伪标题\r"
        "- 伪列表\r"
        "1. 伪序号\r"
        "~~~html\r"
        "<img src=x>\r"
        "[点我](https://evil.invalid)\r"
        "    indented code"
    )

    rendered = _safe_markdown(payload)

    assert "\r" not in rendered
    assert "<img" not in rendered
    assert "&lt;img src=x&gt;" in rendered
    assert "\n\\# 伪标题" in rendered
    assert "\n\\- 伪列表" in rendered
    assert "\n1\\. 伪序号" in rendered
    assert "\n\\~~~html" in rendered
    assert r"\[点我\]\(https\://evil.invalid\)" in rendered
    assert "\n&#32;   indented code" in rendered
    assert rendered.count("\n") == 7


def test_markdown_export_sanitizes_every_dynamic_section() -> None:
    report = _report().model_copy(update={
        "title": "标题\n# 伪造顶级标题",
        "thesis": UNTRUSTED_HTML + "\r- 伪造列表",
    })
    markdown = ReportExporter._to_markdown(report, [{
        "agent_name": "Agent\n# 伪造标题",
        "status": "完成",
        "summary": UNTRUSTED_HTML + "\r1. 伪造步骤",
    }])

    assert "<a href=" not in markdown
    assert "<img src=" not in markdown
    assert "\r" not in markdown
    assert "\n# 伪造" not in markdown
    assert "\n- 伪造列表" not in markdown
    assert "\n1. 伪造步骤" not in markdown
    assert r"&lt;a href='https\://evil.invalid'&gt;" in markdown
