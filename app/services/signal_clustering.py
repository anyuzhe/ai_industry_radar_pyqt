from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Iterable, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.domain.models import Evidence, Signal


__all__ = [
    "ClusterSelection",
    "ClusteringPolicy",
    "SignalMatch",
    "calculate_heat_score",
    "cluster_signals",
    "deduplicate_evidence",
    "evidence_identity",
    "match_signals",
    "merge_signals",
    "normalize_symbol",
    "normalize_text",
    "normalize_theme",
    "normalize_url",
    "recalculate_signal_metrics",
    "select_best_cluster",
    "signal_event_time",
    "title_similarity",
]


_NON_WORD_RE = re.compile(r"[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+")
_MAINLAND_SYMBOL_RE = re.compile(
    r"^(?:(?:SH|SZ|BJ|XSHG|XSHE)[._:-]?)?(\d{6})"
    r"(?:[._:-]?(?:SH|SZ|BJ|XSHG|XSHE))?$"
)
_TRACKING_QUERY_KEYS = {
    "fbclid",
    "gclid",
    "msclkid",
    "spm",
}


@dataclass(frozen=True)
class ClusteringPolicy:
    """Conservative gates used to decide whether two signals describe one event.

    Theme equality and the time window are hard requirements. Conflicting populated
    security codes always reject a match. A shared code permits a lower title threshold;
    missing codes require substantially stronger title similarity.
    """

    time_window: timedelta = timedelta(hours=72)
    symbol_title_threshold: float = 0.64
    company_title_threshold: float = 0.76
    unidentified_title_threshold: float = 0.86

    def __post_init__(self) -> None:
        if self.time_window.total_seconds() < 0:
            raise ValueError("time_window must not be negative")
        for name in (
            "symbol_title_threshold",
            "company_title_threshold",
            "unidentified_title_threshold",
        ):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class SignalMatch:
    matched: bool
    title_similarity: float
    required_similarity: float
    time_delta_hours: float | None
    reason: str


@dataclass(frozen=True)
class ClusterSelection:
    index: int | None
    match: SignalMatch | None


def normalize_text(value: str) -> str:
    """Normalize case, width, whitespace and punctuation without guessing synonyms."""

    normalized = unicodedata.normalize("NFKC", value or "").casefold()
    return _NON_WORD_RE.sub("", normalized)


def normalize_theme(theme: str) -> str:
    return normalize_text(theme)


def normalize_symbol(symbol: str) -> str:
    """Normalize common mainland exchange affixes while preserving other tickers."""

    normalized = unicodedata.normalize("NFKC", symbol or "").upper().strip()
    normalized = re.sub(r"\s+", "", normalized)
    match = _MAINLAND_SYMBOL_RE.fullmatch(normalized)
    if match:
        return match.group(1)
    return normalized


def normalize_url(url: str) -> str:
    """Return a stable URL identity, dropping fragments and common tracking fields."""

    value = unicodedata.normalize("NFKC", url or "").strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return value
    if not parsed.scheme or not parsed.netloc:
        return value

    scheme = parsed.scheme.casefold()
    host = (parsed.hostname or "").casefold()
    try:
        port = parsed.port
    except ValueError:
        return value
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    if parsed.username:
        credentials = parsed.username
        if parsed.password:
            credentials += f":{parsed.password}"
        host = f"{credentials}@{host}"

    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/")
    query_items = [
        (key, item_value)
        for key, item_value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
        and key.casefold() not in _TRACKING_QUERY_KEYS
    ]
    query = urlencode(sorted(query_items))
    return urlunsplit((scheme, host, path, query, ""))


def evidence_identity(evidence: Evidence) -> tuple[str, ...]:
    """Identify evidence by URL, or by source + title + publication date."""

    url = normalize_url(evidence.url)
    if url:
        return ("url", url)
    return (
        "source-title-date",
        normalize_text(evidence.source_name),
        normalize_text(evidence.title),
        evidence.published_at.date().isoformat(),
    )


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _merge_duplicate_evidence(left: Evidence, right: Evidence) -> Evidence:
    """Keep the strongest fields while retaining an existing database identity."""

    preferred, alternate = sorted(
        (left, right),
        key=lambda item: (
            item.quality_score,
            item.official,
            len(item.excerpt.strip()),
            len(item.raw),
        ),
        reverse=True,
    )
    raw = dict(alternate.raw)
    raw.update(preferred.raw)
    return preferred.model_copy(
        update={
            "id": left.id if left.id is not None else right.id,
            "signal_id": (
                left.signal_id if left.signal_id is not None else right.signal_id
            ),
            "published_at": min(
                _naive_utc(left.published_at), _naive_utc(right.published_at)
            ),
            "captured_at": min(
                _naive_utc(left.captured_at), _naive_utc(right.captured_at)
            ),
            "official": left.official or right.official,
            "excerpt": preferred.excerpt or alternate.excerpt,
            "independent_group": (
                preferred.independent_group or alternate.independent_group
            ),
            "raw": raw,
        }
    )


def deduplicate_evidence(items: Iterable[Evidence]) -> list[Evidence]:
    """Deduplicate evidence deterministically while preserving first-seen ordering."""

    result: list[Evidence] = []
    positions: dict[tuple[str, ...], int] = {}
    for item in items:
        identity = evidence_identity(item)
        position = positions.get(identity)
        if position is None:
            positions[identity] = len(result)
            result.append(item.model_copy(deep=True))
        else:
            result[position] = _merge_duplicate_evidence(result[position], item)
    return result


def title_similarity(left: str, right: str) -> float:
    """Character-based similarity suitable for short Chinese and Latin headlines."""

    left_normalized = normalize_text(left)
    right_normalized = normalize_text(right)
    if not left_normalized or not right_normalized:
        return 0.0
    if left_normalized == right_normalized:
        return 1.0

    sequence_ratio = SequenceMatcher(None, left_normalized, right_normalized).ratio()
    shorter, longer = sorted((left_normalized, right_normalized), key=len)
    containment_ratio = len(shorter) / len(longer) if shorter in longer else 0.0

    def bigrams(value: str) -> set[str]:
        if len(value) < 2:
            return {value}
        return {value[index:index + 2] for index in range(len(value) - 1)}

    left_bigrams = bigrams(left_normalized)
    right_bigrams = bigrams(right_normalized)
    union = left_bigrams | right_bigrams
    bigram_jaccard = len(left_bigrams & right_bigrams) / len(union) if union else 0.0
    return round(max(sequence_ratio, containment_ratio, bigram_jaccard), 6)


def signal_event_time(signal: Signal) -> datetime:
    """Use the first publication as a stable event anchor to prevent cluster drift."""

    if signal.evidence:
        return min(_naive_utc(item.published_at) for item in signal.evidence)
    return _naive_utc(signal.captured_at)


def _headline_candidates(signal: Signal) -> list[str]:
    candidates = [signal.title]
    candidates.extend(item.title for item in signal.evidence)
    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        normalized = normalize_text(candidate)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(candidate)
    return result


def _signal_title_similarity(left: Signal, right: Signal) -> float:
    scores = (
        title_similarity(left_title, right_title)
        for left_title in _headline_candidates(left)
        for right_title in _headline_candidates(right)
    )
    return max(scores, default=0.0)


def match_signals(
    left: Signal,
    right: Signal,
    policy: ClusteringPolicy | None = None,
) -> SignalMatch:
    """Evaluate conservative hard gates and return an explainable match result."""

    active_policy = policy or ClusteringPolicy()
    left_theme = normalize_theme(left.theme)
    right_theme = normalize_theme(right.theme)
    if not left_theme or left_theme != right_theme:
        return SignalMatch(False, 0.0, 1.0, None, "normalized themes differ")

    left_time = signal_event_time(left)
    right_time = signal_event_time(right)
    delta_hours = abs((left_time - right_time).total_seconds()) / 3600.0
    if delta_hours > active_policy.time_window.total_seconds() / 3600.0:
        return SignalMatch(False, 0.0, 1.0, round(delta_hours, 3), "outside time window")

    left_symbol = normalize_symbol(left.symbol)
    right_symbol = normalize_symbol(right.symbol)
    if left_symbol and right_symbol and left_symbol != right_symbol:
        return SignalMatch(
            False,
            0.0,
            1.0,
            round(delta_hours, 3),
            "security symbols conflict",
        )

    left_company = normalize_text(left.company)
    right_company = normalize_text(right.company)
    companies_match = bool(left_company and left_company == right_company)
    if left_symbol and right_symbol:
        required_similarity = active_policy.symbol_title_threshold
        identity_reason = "shared security symbol"
    elif companies_match:
        required_similarity = active_policy.company_title_threshold
        identity_reason = "shared company name"
    else:
        required_similarity = active_policy.unidentified_title_threshold
        identity_reason = "missing shared security identity"

    similarity = _signal_title_similarity(left, right)
    matched = similarity >= required_similarity
    reason = (
        f"{identity_reason}; title threshold met"
        if matched
        else f"{identity_reason}; title similarity below threshold"
    )
    return SignalMatch(
        matched,
        similarity,
        required_similarity,
        round(delta_hours, 3),
        reason,
    )


def _metric_as_of(signal: Signal, as_of: datetime | None) -> datetime:
    if as_of is not None:
        return _naive_utc(as_of)
    observed = [_naive_utc(signal.captured_at)]
    observed.extend(_naive_utc(item.captured_at) for item in signal.evidence)
    return max(observed)


def calculate_heat_score(evidence: Sequence[Evidence], as_of: datetime) -> float:
    """Calculate evidence heat from volume, breadth, independence, quality and freshness."""

    if not evidence:
        return 0.0
    now = _naive_utc(as_of)
    platform_count = len(
        {normalize_text(item.source_name) or "unknown" for item in evidence}
    )
    independent_groups = len(
        {
            normalize_text(item.independent_group)
            or normalize_text(item.source_name)
            or evidence_identity(item)[-1]
            for item in evidence
        }
    )
    average_quality = sum(item.quality_score for item in evidence) / len(evidence)
    newest = max(_naive_utc(item.published_at) for item in evidence)
    newest_age_hours = max(0.0, (now - newest).total_seconds() / 3600.0)

    volume_component = min(35.0, 10.0 * math.log2(1 + len(evidence)))
    platform_component = min(25.0, 8.0 * platform_count)
    independence_component = min(20.0, 6.0 * independent_groups)
    quality_component = average_quality * 12.0
    freshness_component = max(0.0, 7.0 * (1.0 - newest_age_hours / (24.0 * 7.0)))
    return round(
        min(
            100.0,
            volume_component
            + platform_component
            + independence_component
            + quality_component
            + freshness_component,
        ),
        2,
    )


def recalculate_signal_metrics(signal: Signal, as_of: datetime | None = None) -> Signal:
    """Return a copy with deduplicated evidence and freshly derived metrics."""

    evidence = deduplicate_evidence(signal.evidence)
    observed_at = _metric_as_of(signal.model_copy(update={"evidence": evidence}), as_of)
    if evidence:
        first_publication = min(_naive_utc(item.published_at) for item in evidence)
        age_days = max(0, int((observed_at - first_publication).total_seconds() // 86400))
    else:
        age_days = 0
    platforms = {
        normalize_text(item.source_name) or "unknown"
        for item in evidence
    }
    return signal.model_copy(
        update={
            "evidence": evidence,
            "source_count": len(evidence),
            "platform_count": len(platforms),
            "theme_age_days": age_days,
            "heat_score": calculate_heat_score(evidence, observed_at),
        },
        deep=True,
    )


def merge_signals(
    base: Signal,
    incoming: Signal,
    *,
    policy: ClusteringPolicy | None = None,
    as_of: datetime | None = None,
    require_match: bool = True,
) -> Signal:
    """Merge two matching signals without mutating either input.

    The base signal keeps its id/status so callers can safely use it as an existing
    database cluster. Set ``require_match=False`` only after an external match decision.
    """

    if require_match:
        result = match_signals(base, incoming, policy)
        if not result.matched:
            raise ValueError(f"signals do not match: {result.reason}")

    tags = list(dict.fromkeys([*base.tags, *incoming.tags]))
    merged = base.model_copy(
        update={
            "summary": max((base.summary, incoming.summary), key=len),
            "symbol": base.symbol or incoming.symbol,
            "company": base.company or incoming.company,
            "captured_at": max(
                _naive_utc(base.captured_at), _naive_utc(incoming.captured_at)
            ),
            "evidence": [*base.evidence, *incoming.evidence],
            "tags": tags,
        },
        deep=True,
    )
    return recalculate_signal_metrics(merged, as_of=as_of)


def select_best_cluster(
    incoming: Signal,
    clusters: Sequence[Signal],
    policy: ClusteringPolicy | None = None,
) -> ClusterSelection:
    """Select the strongest eligible cluster; return no selection on ambiguous ties."""

    matches: list[tuple[int, SignalMatch]] = []
    for index, cluster in enumerate(clusters):
        result = match_signals(cluster, incoming, policy)
        if result.matched:
            matches.append((index, result))
    if not matches:
        return ClusterSelection(None, None)
    matches.sort(
        key=lambda item: (
            item[1].title_similarity,
            -(item[1].time_delta_hours or 0.0),
        ),
        reverse=True,
    )
    if (
        len(matches) > 1
        and abs(matches[0][1].title_similarity - matches[1][1].title_similarity) < 0.02
    ):
        return ClusterSelection(None, None)
    return ClusterSelection(matches[0][0], matches[0][1])


def cluster_signals(
    signals: Iterable[Signal],
    *,
    policy: ClusteringPolicy | None = None,
    as_of: datetime | None = None,
) -> list[Signal]:
    """Cluster signals in event-time order using conservative, explainable matching."""

    active_policy = policy or ClusteringPolicy()
    ordered = sorted(signals, key=lambda item: (signal_event_time(item), item.title))
    clusters: list[Signal] = []
    for signal in ordered:
        selection = select_best_cluster(signal, clusters, active_policy)
        if selection.index is None:
            clusters.append(recalculate_signal_metrics(signal, as_of=as_of))
            continue
        clusters[selection.index] = merge_signals(
            clusters[selection.index],
            signal,
            policy=active_policy,
            as_of=as_of,
        )
    return clusters
