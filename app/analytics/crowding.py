from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.domain.models import Evidence, SourceKind


@dataclass(frozen=True)
class CrowdingResult:
    crowding_score: float
    independence_score: float
    platform_concentration: float
    repeated_phrase_score: float
    social_ratio: float
    independent_groups: int
    official_count: int
    warnings: list[str]


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _title_similarity(evidence: list[Evidence]) -> float:
    titles = [item.title.strip().lower() for item in evidence if len(item.title.strip()) >= 5]
    if len(titles) < 2:
        return 0.0
    values: list[float] = []
    for index, left in enumerate(titles):
        for right in titles[index + 1:]:
            values.append(SequenceMatcher(None, left, right).ratio())
    return sum(values) / len(values) if values else 0.0


def assess_crowding(
    evidence: list[Evidence],
    theme_age_days: int,
    heat_score: float,
    hot_days_warning: int = 4,
    concentration_warning: float = 0.62,
    repeated_phrase_warning: float = 0.70,
) -> CrowdingResult:
    if not evidence:
        return CrowdingResult(
            crowding_score=_clamp(heat_score * 0.6),
            independence_score=0.0,
            platform_concentration=1.0,
            repeated_phrase_score=0.0,
            social_ratio=0.0,
            independent_groups=0,
            official_count=0,
            warnings=["没有证据条目，不能判断来源独立性"],
        )

    source_counts = Counter(item.source_name or "unknown" for item in evidence)
    total = len(evidence)
    hhi = sum((count / total) ** 2 for count in source_counts.values())
    groups = {
        item.independent_group.strip() or item.source_name.strip() or f"evidence-{index}"
        for index, item in enumerate(evidence)
    }
    official_count = sum(item.official for item in evidence)
    social_count = sum(item.source_kind == SourceKind.SOCIAL for item in evidence)
    social_ratio = social_count / total
    repeated = _title_similarity(evidence)
    quality = sum(item.quality_score for item in evidence) / total

    age_pressure = _clamp((theme_age_days - max(0, hot_days_warning - 1)) * 18.0)
    concentration_pressure = _clamp(hhi * 100.0)
    repeat_pressure = _clamp(repeated * 100.0)
    crowding = _clamp(
        heat_score * 0.38
        + concentration_pressure * 0.20
        + repeat_pressure * 0.17
        + age_pressure * 0.15
        + social_ratio * 100.0 * 0.10
    )

    group_component = _clamp(len(groups) / max(2, total) * 100.0)
    official_component = _clamp(official_count * 30.0)
    concentration_inverse = _clamp((1.0 - hhi) * 100.0)
    independence = _clamp(
        group_component * 0.38
        + official_component * 0.24
        + quality * 100.0 * 0.23
        + concentration_inverse * 0.15
    )

    warnings: list[str] = []
    if theme_age_days >= hot_days_warning:
        warnings.append(f"主题已连续活跃 {theme_age_days} 天，接近或超过追热点风险窗口")
    if hhi >= concentration_warning:
        warnings.append("来源高度集中，多个帖子不等于多个独立信源")
    if repeated >= repeated_phrase_warning:
        warnings.append("标题/措辞高度重复，可能存在同源转载")
    if social_ratio >= 0.70:
        warnings.append("证据主要来自社交平台，需补充公告、产业或财务验证")
    if official_count == 0:
        warnings.append("尚无官方证据")

    return CrowdingResult(
        crowding_score=round(crowding, 2),
        independence_score=round(independence, 2),
        platform_concentration=round(hhi, 4),
        repeated_phrase_score=round(repeated, 4),
        social_ratio=round(social_ratio, 4),
        independent_groups=len(groups),
        official_count=official_count,
        warnings=warnings,
    )
