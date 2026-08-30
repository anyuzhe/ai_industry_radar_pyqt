from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from app.data.base import DataSource
from app.domain.models import Evidence, Signal, SourceKind


class MockDataSource(DataSource):
    name = "mock"

    def health_check(self) -> dict[str, object]:
        return {
            "source_name": self.name,
            "status": "正常",
            "latency_ms": 3,
            "last_success_at": datetime.now(),
            "last_error": "",
            "records_today": 12,
            "quality_score": 0.70,
        }

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        now = datetime.now().replace(microsecond=0)
        source_sets = [
            (
                "晶圆厂扩产传导至超高洁净零部件",
                "半导体扩产",
                "D001",
                "演示·洁净系统A",
                3,
                38,
                [
                    Evidence(
                        source_name="演示交易所公告",
                        source_kind=SourceKind.ANNOUNCEMENT,
                        title="关于新增产线交付节奏的演示公告",
                        published_at=now - timedelta(hours=8),
                        official=True,
                        independent_group="official-company",
                        excerpt="纯演示数据：订单交付和合同负债需在确认日复核。",
                        quality_score=0.92,
                    ),
                    Evidence(
                        source_name="演示产业媒体",
                        source_kind=SourceKind.NEWS,
                        title="设备厂交付扩张带动洁净流体系统需求",
                        published_at=now - timedelta(hours=12),
                        independent_group="industry-media-1",
                        excerpt="纯演示数据：产业链出现交付增长线索。",
                        quality_score=0.80,
                    ),
                    Evidence(
                        source_name="演示招标平台",
                        source_kind=SourceKind.OFFICIAL,
                        title="新建产线气体系统招标计划",
                        published_at=now - timedelta(days=1),
                        official=True,
                        independent_group="tender-platform",
                        excerpt="纯演示数据：招标日期可作为未来确认时刻。",
                        quality_score=0.88,
                    ),
                ],
            ),
            (
                "电池材料板块在低位出现毛利率改善线索",
                "电池材料",
                "D002",
                "演示·材料B",
                2,
                44,
                [
                    Evidence(
                        source_name="演示财报预告",
                        source_kind=SourceKind.ANNOUNCEMENT,
                        title="毛利率环比改善及亏损收窄说明",
                        published_at=now - timedelta(hours=18),
                        official=True,
                        independent_group="official-company-b",
                        excerpt="纯演示数据：净利润尚未转正，需观察现金流。",
                        quality_score=0.91,
                    ),
                    Evidence(
                        source_name="演示价格数据库",
                        source_kind=SourceKind.MARKET,
                        title="关键材料库存下降、价格止跌",
                        published_at=now - timedelta(days=2),
                        independent_group="commodity-data",
                        excerpt="纯演示数据：价格拐点尚未形成长期趋势。",
                        quality_score=0.78,
                    ),
                ],
            ),
            (
                "机器人概念连续四日占据多平台热榜",
                "机器人热点",
                "D003",
                "演示·机器人C",
                5,
                91,
                [
                    Evidence(
                        source_name="演示微博热榜",
                        source_kind=SourceKind.SOCIAL,
                        title="机器人概念爆发，热门公司名单",
                        published_at=now - timedelta(hours=1),
                        independent_group="social-copy-cluster",
                        excerpt="纯演示数据：多条内容可能为同源转载。",
                        quality_score=0.45,
                    ),
                    Evidence(
                        source_name="演示短视频热榜",
                        source_kind=SourceKind.SOCIAL,
                        title="机器人概念爆发，热门公司名单来了",
                        published_at=now - timedelta(hours=2),
                        independent_group="social-copy-cluster",
                        excerpt="纯演示数据：标题高度相似。",
                        quality_score=0.42,
                    ),
                    Evidence(
                        source_name="演示社区热帖",
                        source_kind=SourceKind.SOCIAL,
                        title="机器人热门公司名单：下一只龙头？",
                        published_at=now - timedelta(hours=3),
                        independent_group="social-copy-cluster",
                        excerpt="纯演示数据：缺少官方催化。",
                        quality_score=0.40,
                    ),
                ],
            ),
            (
                "注销式回购方案进入股东大会确认阶段",
                "注销式回购",
                "D004",
                "演示·消费D",
                1,
                35,
                [
                    Evidence(
                        source_name="演示交易所公告",
                        source_kind=SourceKind.ANNOUNCEMENT,
                        title="回购股份注销暨减少注册资本的演示公告",
                        published_at=now - timedelta(hours=6),
                        official=True,
                        independent_group="official-company-d",
                        excerpt="纯演示数据：需核对回购资金、实施进度和股东大会日期。",
                        quality_score=0.94,
                    ),
                    Evidence(
                        source_name="演示公司官网",
                        source_kind=SourceKind.OFFICIAL,
                        title="股东大会会议资料",
                        published_at=now - timedelta(hours=9),
                        official=True,
                        independent_group="company-site-d",
                        excerpt="纯演示数据：会议结果是确认时刻。",
                        quality_score=0.90,
                    ),
                ],
            ),
        ]
        result: list[Signal] = []
        for title, theme, symbol, company, age, heat, evidence in source_sets:
            result.append(Signal(
                title=title,
                theme=theme,
                summary=f"演示信号：{title}。仅用于验证工作流，不代表真实证券信息。",
                symbol=symbol,
                company=company,
                captured_at=now,
                source_count=len(evidence),
                platform_count=len({item.source_name for item in evidence}),
                theme_age_days=age,
                heat_score=heat,
                evidence=evidence,
                tags=["DEMO", "非投资建议"],
            ))
        return result

    def price_history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        dates = pd.bdate_range(start=start, end=end)
        if len(dates) < 2:
            return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
        seed = sum(ord(char) for char in symbol) % (2**32 - 1)
        rng = np.random.default_rng(seed)
        drift_map = {"D001": 0.0007, "D002": 0.0003, "D003": 0.0012, "D004": 0.0004}
        drift = drift_map.get(symbol, 0.0002)
        returns = rng.normal(drift, 0.018, len(dates))
        close = 10 * np.exp(np.cumsum(returns))
        open_ = close * (1 + rng.normal(0, 0.006, len(dates)))
        high = np.maximum(open_, close) * (1 + rng.uniform(0.001, 0.025, len(dates)))
        low = np.minimum(open_, close) * (1 - rng.uniform(0.001, 0.025, len(dates)))
        volume = rng.integers(500_000, 9_000_000, len(dates))
        return pd.DataFrame({
            "date": dates,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        })
