from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.domain.models import Evidence, Signal, SourceKind


NOW = datetime(2026, 8, 30, 12, 0)


def _clear_signal_graph(app_context) -> None:
    with app_context.db.transaction() as conn:
        for table in ("confirmations", "candidates", "evidence", "signals"):
            conn.execute(f"DELETE FROM {table}")


def _signal(
    title: str,
    *,
    source: str,
    url: str,
    theme: str = "半导体设备",
    symbol: str = "600001.SH",
    official: bool = False,
    published_at: datetime = NOW,
) -> Signal:
    return Signal(
        title=title,
        theme=theme,
        symbol=symbol,
        company="样例科技",
        captured_at=NOW,
        evidence=[
            Evidence(
                source_name=source,
                source_kind=(
                    SourceKind.ANNOUNCEMENT if official else SourceKind.NEWS
                ),
                title=title,
                url=url,
                published_at=published_at,
                captured_at=NOW,
                official=official,
                independent_group=source,
                quality_score=0.95 if official else 0.78,
            )
        ],
    )


def test_signal_service_merges_sources_and_deduplicates_tracking_urls(
    app_context,
) -> None:
    _clear_signal_graph(app_context)
    original = _signal(
        "样例科技获得晶圆厂设备订单",
        source="产业媒体",
        url="https://example.test/order/1?utm_source=rss#content",
        published_at=NOW - timedelta(hours=3),
    )
    first = app_context.signals.ingest_signals([original], rescore=False)
    signal_id = int(first["signal_ids"][0])

    duplicate_url = _signal(
        "样例科技获晶圆厂设备订单",
        source="转载媒体",
        url="https://example.test/order/1?utm_campaign=feed",
        theme="半导体-设备",
        symbol="SH600001",
        published_at=NOW - timedelta(hours=2),
    )
    independent_official = _signal(
        "样例科技晶圆厂设备订单公告",
        source="交易所公告",
        url="https://exchange.example.test/announcement/88",
        theme="半导体 设备",
        symbol="600001.XSHG",
        official=True,
        published_at=NOW - timedelta(hours=1),
    )
    merged = app_context.signals.ingest_signals(
        [duplicate_url, independent_official], rescore=False
    )

    assert first["inserted_signals"] == 1
    assert merged["inserted_signals"] == 0
    assert merged["merged_signals"] == 1
    assert merged["inserted_evidence"] == 1
    assert merged["skipped_evidence"] == 1
    assert merged["signal_ids"] == [signal_id]
    assert app_context.db.table_count("signals") == 1
    assert app_context.db.table_count("evidence") == 2

    persisted = app_context.db.get_signal(signal_id)
    assert persisted is not None
    assert persisted.source_count == 2
    assert persisted.platform_count == 2
    assert {item.source_name for item in persisted.evidence} == {
        "产业媒体",
        "交易所公告",
    }

    replay = app_context.signals.ingest_signals(
        [duplicate_url, independent_official], rescore=False
    )
    assert replay["inserted_signals"] == 0
    assert replay["inserted_evidence"] == 0
    assert replay["skipped_evidence"] == 2
    assert app_context.db.table_count("signals") == 1
    assert app_context.db.table_count("evidence") == 2


def test_signal_merge_accepts_mixed_timezone_timestamps(app_context) -> None:
    _clear_signal_graph(app_context)
    shanghai = timezone(timedelta(hours=8))
    first = _signal(
        "样例科技获得晶圆厂设备订单",
        source="交易所",
        url="https://example.test/aware",
        published_at=NOW.replace(tzinfo=shanghai),
    ).model_copy(update={"captured_at": NOW.replace(tzinfo=shanghai)})
    second = _signal(
        "样例科技晶圆厂设备订单落地",
        source="产业媒体",
        url="https://example.test/naive",
        published_at=NOW - timedelta(hours=1),
    )

    app_context.signals.ingest_signals([first], rescore=False)
    result = app_context.signals.ingest_signals([second], rescore=False)

    assert result["merged_signals"] == 1
    assert app_context.db.table_count("signals") == 1
    assert app_context.db.table_count("evidence") == 2
