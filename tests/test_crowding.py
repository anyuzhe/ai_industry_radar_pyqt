from __future__ import annotations

from datetime import datetime

from app.analytics.crowding import assess_crowding
from app.domain.models import Evidence, SourceKind


def evidence(source: str, title: str, group: str, kind: SourceKind, official: bool = False) -> Evidence:
    return Evidence(
        source_name=source,
        source_kind=kind,
        title=title,
        published_at=datetime(2026, 8, 30, 8, 0),
        independent_group=group,
        official=official,
        quality_score=0.8,
    )


def test_social_reposts_are_crowded_and_not_independent() -> None:
    items = [
        evidence("平台A", "机器人概念重大利好马上爆发", "same-origin", SourceKind.SOCIAL),
        evidence("平台A", "机器人概念重大利好马上爆发！", "same-origin", SourceKind.SOCIAL),
        evidence("平台A", "机器人概念重大利好马上爆发", "same-origin", SourceKind.SOCIAL),
        evidence("平台B", "机器人概念重大利好马上爆发", "same-origin", SourceKind.SOCIAL),
    ]
    result = assess_crowding(items, theme_age_days=9, heat_score=93)
    assert result.crowding_score >= 75
    assert result.independent_groups == 1
    assert result.official_count == 0
    assert result.repeated_phrase_score >= 0.9
    assert any("同源转载" in item or "高度重复" in item for item in result.warnings)


def test_official_independent_sources_reduce_crowding() -> None:
    items = [
        evidence("交易所", "公司扩产项目审议公告", "official-company", SourceKind.ANNOUNCEMENT, True),
        evidence("招标平台", "气体系统公开招标计划", "official-tender", SourceKind.OFFICIAL, True),
        evidence("产业媒体", "设备交付节奏跟踪", "industry-a", SourceKind.NEWS),
    ]
    result = assess_crowding(items, theme_age_days=2, heat_score=32)
    assert result.crowding_score < 55
    assert result.independence_score > 65
    assert result.independent_groups == 3
    assert result.official_count == 2
