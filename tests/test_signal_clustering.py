from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.domain.models import Evidence, Signal, SourceKind
from app.services.signal_clustering import (
    ClusteringPolicy,
    calculate_heat_score,
    cluster_signals,
    deduplicate_evidence,
    evidence_identity,
    match_signals,
    merge_signals,
    normalize_symbol,
    normalize_theme,
)


NOW = datetime(2026, 8, 30, 12, 0)


def _evidence(
    title: str,
    *,
    source: str = "产业媒体",
    url: str = "",
    published_at: datetime = NOW,
    group: str = "",
    quality: float = 0.75,
    official: bool = False,
) -> Evidence:
    return Evidence(
        source_name=source,
        source_kind=SourceKind.OFFICIAL if official else SourceKind.NEWS,
        title=title,
        url=url,
        published_at=published_at,
        captured_at=NOW,
        independent_group=group or source,
        quality_score=quality,
        official=official,
    )


def _signal(
    title: str,
    *,
    theme: str = "半导体设备",
    symbol: str = "600001.SH",
    company: str = "样例科技",
    evidence: list[Evidence] | None = None,
) -> Signal:
    items = evidence or [_evidence(title)]
    return Signal(
        title=title,
        theme=theme,
        symbol=symbol,
        company=company,
        captured_at=NOW,
        evidence=items,
    )


def test_normalization_handles_width_punctuation_and_mainland_symbol_affixes() -> None:
    assert normalize_theme(" 半导体－设备 / 扩产 ") == "半导体设备扩产"
    assert normalize_symbol("SH.600001") == "600001"
    assert normalize_symbol("600001.XSHG") == "600001"
    assert normalize_symbol(" aapl.us ") == "AAPL.US"


def test_matching_requires_theme_time_and_non_conflicting_symbol() -> None:
    left = _signal("样例科技获得晶圆厂设备订单")
    right = _signal(
        "样例科技获晶圆厂设备订单",
        theme="半导体-设备",
        symbol="SH600001",
        evidence=[
            _evidence(
                "样例科技获晶圆厂设备订单",
                published_at=NOW + timedelta(hours=20),
            )
        ],
    )
    result = match_signals(left, right)
    assert result.matched is True
    assert result.required_similarity == ClusteringPolicy().symbol_title_threshold

    conflicting_symbol = right.model_copy(update={"symbol": "600002.SH"})
    assert match_signals(left, conflicting_symbol).reason == "security symbols conflict"
    assert match_signals(left, right.model_copy(update={"theme": "电池材料"})).matched is False

    too_late = right.model_copy(
        update={
            "evidence": [
                _evidence(
                    right.title,
                    published_at=NOW + timedelta(hours=73),
                )
            ]
        }
    )
    assert match_signals(left, too_late).reason == "outside time window"


def test_missing_security_identity_uses_stricter_title_threshold() -> None:
    left = _signal(
        "晶圆厂扩产推动洁净设备需求",
        symbol="",
        company="",
    )
    loose = _signal(
        "晶圆厂扩产带来设备需求增长",
        symbol="",
        company="",
    )
    exact = _signal(
        "晶圆厂扩产推动洁净设备需求",
        symbol="",
        company="",
    )
    loose_result = match_signals(left, loose)
    assert loose_result.required_similarity == ClusteringPolicy().unidentified_title_threshold
    assert loose_result.matched is False
    assert match_signals(left, exact).matched is True


def test_evidence_deduplicates_by_url_or_source_title_and_date() -> None:
    by_url_low = _evidence(
        "原始标题",
        url="HTTPS://Example.com/news/1/?utm_source=feed#part",
        quality=0.4,
    )
    by_url_high = _evidence(
        "修订标题",
        source="交易所",
        url="https://example.com/news/1",
        quality=0.95,
        official=True,
    )
    no_url = _evidence("同一公告", source="公司官网", published_at=NOW)
    no_url_duplicate = _evidence(
        " 同一 公告 ",
        source="公司 官网",
        published_at=NOW + timedelta(hours=3),
    )
    next_day = _evidence(
        "同一公告",
        source="公司官网",
        published_at=NOW + timedelta(days=1),
    )

    result = deduplicate_evidence(
        [by_url_low, by_url_high, no_url, no_url_duplicate, next_day]
    )
    assert len(result) == 3
    assert result[0].official is True
    assert result[0].quality_score == 0.95
    assert evidence_identity(no_url) == evidence_identity(no_url_duplicate)
    assert evidence_identity(no_url) != evidence_identity(next_day)


def test_merge_recalculates_counts_age_and_heat_without_mutating_inputs() -> None:
    duplicate_url = "https://example.test/order/1"
    left = _signal(
        "样例科技获得晶圆厂设备订单",
        evidence=[
            _evidence(
                "样例科技获得晶圆厂设备订单",
                source="产业媒体",
                url=duplicate_url,
                published_at=NOW - timedelta(days=3, hours=1),
                group="media-a",
            )
        ],
    )
    right = _signal(
        "样例科技获晶圆厂设备订单",
        symbol="SH600001",
        evidence=[
            _evidence(
                "样例科技获得晶圆厂设备订单",
                source="产业媒体",
                url=f"{duplicate_url}?utm_campaign=test",
                published_at=NOW - timedelta(days=3),
                group="media-a",
            ),
            _evidence(
                "样例科技订单公告",
                source="交易所",
                url="https://example.test/announcement/2",
                published_at=NOW - timedelta(hours=2),
                group="official-exchange",
                quality=0.98,
                official=True,
            ),
        ],
    )

    merged = merge_signals(left, right, as_of=NOW)
    assert len(left.evidence) == 1
    assert len(right.evidence) == 2
    assert merged.source_count == 2
    assert merged.platform_count == 2
    assert merged.theme_age_days == 3
    assert merged.heat_score == calculate_heat_score(merged.evidence, NOW)


def test_cluster_signals_keeps_different_codes_and_stale_events_separate() -> None:
    first = _signal("样例科技获得晶圆厂设备订单")
    duplicate = _signal(
        "样例科技获晶圆厂设备订单",
        symbol="SH600001",
        evidence=[
            _evidence(
                "样例科技获晶圆厂设备订单",
                source="交易所",
                url="https://example.test/2",
                published_at=NOW + timedelta(hours=4),
            )
        ],
    )
    other_security = duplicate.model_copy(update={"symbol": "600002.SH"})
    stale = duplicate.model_copy(
        update={
            "evidence": [
                _evidence(
                    duplicate.title,
                    source="另一媒体",
                    published_at=NOW + timedelta(days=5),
                )
            ]
        }
    )

    clusters = cluster_signals([stale, duplicate, other_security, first], as_of=NOW)
    assert len(clusters) == 3
    assert sorted(cluster.source_count for cluster in clusters) == [1, 1, 2]


def test_merge_rejects_non_matching_signals_by_default() -> None:
    with pytest.raises(ValueError, match="security symbols conflict"):
        merge_signals(
            _signal("样例科技获得晶圆厂设备订单", symbol="600001.SH"),
            _signal("样例科技获得晶圆厂设备订单", symbol="600002.SH"),
        )
