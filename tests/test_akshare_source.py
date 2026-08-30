from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from app.data.akshare_source import AKShareDataSource
from app.domain.models import SourceKind


def test_akshare_price_history_uses_market_qualified_tencent_symbol(
    monkeypatch,
) -> None:
    calls: list[dict[str, str]] = []

    class FakeAK:
        @staticmethod
        def stock_zh_a_hist_tx(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame([
                {
                    "date": "2026-08-28",
                    "open": 4600.0,
                    "high": 4620.0,
                    "low": 4590.0,
                    "close": 4609.18,
                    "volume": 100.0,
                    "amount": 200.0,
                }
            ])

    monkeypatch.setattr(AKShareDataSource, "_ak", staticmethod(lambda: FakeAK()))
    frame = AKShareDataSource().price_history(
        "000300.SH", date(2026, 8, 1), date(2026, 8, 30)
    )

    assert calls[0]["symbol"] == "sh000300"
    assert calls[0]["adjust"] == "qfq"
    assert frame.iloc[-1]["close"] == 4609.18
    assert list(frame.columns) == [
        "date", "open", "high", "low", "close", "volume", "amount"
    ]


def test_akshare_announcements_become_filtered_real_stock_signals(
    monkeypatch,
) -> None:
    now = datetime.now()
    recent_day = now.date() - timedelta(days=1)
    frame = pd.DataFrame([
        {
            "代码": "688525",
            "名称": "佰维存储",
            "公告标题": "佰维存储:关于参加人工智能行业业绩说明会的公告",
            "公告类型": "其他",
            "公告日期": pd.Timestamp(recent_day),
            "网址": "https://data.example.test/notice/ai",
        },
        {
            "代码": "600000",
            "名称": "普通公司",
            "公告标题": "普通公司:关于变更办公地址的公告",
            "公告类型": "信息变更",
            "公告日期": pd.Timestamp(recent_day),
            "网址": "https://data.example.test/notice/address",
        },
        {
            "代码": "920092",
            "名称": "北交所样例",
            "公告标题": "机器人项目公告",
            "公告类型": "重大事项",
            "公告日期": pd.Timestamp(recent_day),
            "网址": "https://data.example.test/notice/bse",
        },
    ])
    source = AKShareDataSource(
        max_announcements_per_scan=5,
        max_announcement_lookback_days=5,
        announcement_keywords=["人工智能", "机器人"],
    )
    monkeypatch.setattr(
        source,
        "announcements",
        lambda day: frame if day == recent_day else pd.DataFrame(),
    )

    signals = source.fetch_signals(since=now - timedelta(days=2))

    assert len(signals) == 1
    signal = signals[0]
    assert signal.symbol == "688525"
    assert signal.company == "佰维存储"
    assert signal.theme == "人工智能"
    assert signal.evidence[0].source_kind is SourceKind.ANNOUNCEMENT
    assert signal.evidence[0].official is False
    assert signal.evidence[0].url.endswith("/notice/ai")


def test_akshare_filter_ignores_keywords_that_only_appear_in_company_identity() -> None:
    frame = pd.DataFrame([
        {
            "代码": "688525",
            "名称": "佰维存储",
            "公告标题": "佰维存储:2026年半年度利润分配预案的公告",
            "公告类型": "分配预案",
        },
        {
            "代码": "300831",
            "名称": "ST派瑞",
            "公告标题": (
                "ST派瑞:西安派瑞功率半导体变流技术股份有限公司章程"
                "(2026年8月)"
            ),
            "公告类型": "公司章程",
        },
        {
            "代码": "600186",
            "名称": "莲花控股",
            "公告标题": (
                "莲花控股:莲花控股股份有限公司关于转型算力业务"
                "相关进展情况的公告"
            ),
            "公告类型": "其他",
        },
        {
            "代码": "688981",
            "名称": "技术公司",
            "公告标题": "技术公司:关于存储芯片产品进展的公告",
            "公告类型": "其他",
        },
        {
            "代码": "688131",
            "名称": "皓元医药",
            "公告标题": (
                "皓元医药:关于子公司开立募集资金专项账户并签署"
                "募集资金专户存储三方监管协议的公告"
            ),
            "公告类型": "签订协议",
        },
    ])
    source = AKShareDataSource(
        announcement_keywords=["存储", "半导体", "算力"]
    )

    selected = source._industry_rows(frame)

    assert list(selected["代码"]) == ["600186", "688981"]
    assert selected.iloc[0]["_industry_keyword"] == "算力"
    assert selected.iloc[1]["_industry_keyword"] == "存储"


def test_akshare_date_only_disclosures_are_not_dropped_by_time_of_day(
    monkeypatch,
) -> None:
    now = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0)
    day = now.date() - timedelta(days=1)
    frame = pd.DataFrame([
        {
            "代码": "600186",
            "名称": "莲花控股",
            "公告标题": "关于算力业务进展情况的公告",
            "公告类型": "其他",
            "公告日期": pd.Timestamp(datetime.combine(day, datetime.min.time())),
            "网址": "https://data.example.test/notice/compute",
        }
    ])
    source = AKShareDataSource(announcement_keywords=["算力"])
    monkeypatch.setattr(
        source,
        "announcements",
        lambda value: frame if value == day else pd.DataFrame(),
    )

    signals = source.fetch_signals(since=now - timedelta(hours=24))

    assert len(signals) == 1
    assert signals[0].symbol == "600186"
