from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from app.data.base import DataSource, DataSourceError
from app.domain.models import Evidence, Signal, SourceKind


_DEFAULT_INDUSTRY_KEYWORDS = (
    "人工智能", "大模型", "算力", "芯片", "半导体", "机器人", "数据中心",
    "光模块", "服务器", "液冷", "GPU", "存储", "智能驾驶", "自动驾驶", "云计算",
)

_AMBIGUOUS_KEYWORD_PATTERNS = {
    # “募集资金专户存储” is a banking-compliance phrase, not a storage-industry
    # event.  A bare substring match would create pharmaceutical false positives.
    "存储": re.compile(
        r"(?:存储(?:芯片|器|产品|技术|业务|系统|设备|解决方案)|"
        r"数据存储|闪存|DRAM|NAND)",
        flags=re.IGNORECASE,
    ),
}


class AKShareDataSource(DataSource):
    name = "akshare"

    def __init__(
        self,
        *,
        max_announcements_per_scan: int = 12,
        max_announcement_lookback_days: int = 3,
        quality_score: float = 0.88,
        announcement_keywords: list[str] | None = None,
    ) -> None:
        self.max_announcements_per_scan = max(1, int(max_announcements_per_scan))
        self.max_announcement_lookback_days = max(
            1, int(max_announcement_lookback_days)
        )
        self.quality_score = max(0.0, min(1.0, float(quality_score)))
        self.announcement_keywords = tuple(
            str(value).strip()
            for value in (announcement_keywords or _DEFAULT_INDUSTRY_KEYWORDS)
            if str(value).strip()
        )

    @staticmethod
    def _ak():
        try:
            import akshare as ak
        except ImportError as exc:
            raise DataSourceError("未安装 akshare，请执行 pip install -r requirements-live.txt") from exc
        return ak

    def health_check(self) -> dict[str, Any]:
        started = datetime.now()
        try:
            self._ak()
            return {
                "source_name": self.name, "status": "已加载", "latency_ms": 0,
                "last_success_at": started, "last_error": "", "records_today": 0,
                "quality_score": 0.80,
            }
        except Exception as exc:
            return {
                "source_name": self.name, "status": "异常", "latency_ms": 0,
                "last_success_at": None, "last_error": str(exc), "records_today": 0,
                "quality_score": 0.0,
            }

    def price_history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        ak = self._ak()
        market_symbol = self._market_symbol(symbol)
        raw = ak.stock_zh_a_hist_tx(
            symbol=market_symbol,
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            adjust="qfq",
        )
        rename = {
            "日期": "date", "开盘": "open", "最高": "high", "最低": "low",
            "收盘": "close", "成交量": "volume", "成交额": "amount",
        }
        frame = raw.rename(columns=rename)
        required = ["date", "open", "high", "low", "close", "volume"]
        missing = [col for col in required if col not in frame.columns]
        if missing:
            raise DataSourceError(f"AKShare 行情字段缺失：{missing}")
        frame["date"] = pd.to_datetime(frame["date"])
        return frame[required + (["amount"] if "amount" in frame.columns else [])].copy()

    def fetch_signals(self, since: datetime | None = None) -> list[Signal]:
        """Convert recent company disclosures into stock-addressable signals.

        AKShare's announcement dataset is an aggregation of public company
        disclosures.  Keeping the stock code on each signal lets the live
        pipeline join the disclosure to real market prices without guessing a
        symbol from free-form news text.
        """

        now = datetime.now()
        requested_since = since or (now - timedelta(days=2))
        earliest = max(
            requested_since,
            now - timedelta(days=self.max_announcement_lookback_days),
        )
        frames: list[pd.DataFrame] = []
        matched_rows = 0
        day = now.date()
        while day >= earliest.date():
            frame = self.announcements(day)
            if not frame.empty:
                selected = self._industry_rows(frame)
                if not selected.empty:
                    frames.append(selected.copy())
                    matched_rows += len(selected)
                    if matched_rows >= self.max_announcements_per_scan:
                        break
            day -= timedelta(days=1)
        if not frames:
            return []

        rows = pd.concat(frames, ignore_index=True)
        required = {"代码", "名称", "公告标题", "公告日期", "网址"}
        missing = sorted(required.difference(rows.columns))
        if missing:
            raise DataSourceError(f"AKShare 公告字段缺失：{missing}")
        rows["_published"] = pd.to_datetime(rows["公告日期"], errors="coerce")
        rows = rows.dropna(subset=["_published"])
        # The upstream feed exposes a disclosure date but no reliable time of
        # day.  Compare calendar dates so a midnight timestamp is not wrongly
        # discarded by a 48-hour scan launched later in the day.
        rows = rows[rows["_published"].dt.date >= earliest.date()]
        score_column = "_industry_relevance"
        if score_column not in rows.columns:
            rows[score_column] = 0
        rows = rows.sort_values(
            ["_published", score_column], ascending=[False, False]
        )
        rows = rows.drop_duplicates(subset=["网址", "公告标题"], keep="first")
        rows = rows.head(self.max_announcements_per_scan)

        result: list[Signal] = []
        for _, row in rows.iterrows():
            symbol = str(row.get("代码") or "").strip().split(".")[0].zfill(6)
            title = str(row.get("公告标题") or "").strip()
            company = str(row.get("名称") or "").strip()
            if (
                len(symbol) != 6
                or not symbol.isdigit()
                or symbol[0] not in {"0", "3", "6"}
                or not title
            ):
                continue
            announcement_type = str(row.get("公告类型") or "公司公告").strip()
            published = row["_published"].to_pydatetime()
            if published.tzinfo is not None:
                published = published.replace(tzinfo=None)
            raw = {
                str(key): self._json_value(value)
                for key, value in row.items()
                if key not in {
                    "_published", "_industry_relevance", "_industry_keyword"
                }
            }
            industry_theme = str(row.get("_industry_keyword") or "AI 产业").strip()
            evidence = Evidence(
                source_name="上市公司公告（AKShare 聚合）",
                source_kind=SourceKind.ANNOUNCEMENT,
                title=title,
                url=str(row.get("网址") or "").strip(),
                published_at=published,
                # The document is a company disclosure, but this URL is an
                # Eastmoney aggregation page rather than the exchange original.
                # Keep the announcement type without falsely passing the
                # official-evidence safety gate.
                official=False,
                independent_group=f"company-disclosure:{symbol}",
                excerpt=f"{company} · {announcement_type}",
                quality_score=self.quality_score,
                raw=raw,
            )
            result.append(Signal(
                title=title,
                theme=industry_theme,
                summary=(
                    f"{company}发布{industry_theme}相关{announcement_type}，"
                    "需结合原文、行情和独立来源复核。"
                ),
                symbol=symbol,
                company=company,
                captured_at=now,
                source_count=1,
                platform_count=1,
                theme_age_days=max(0, (now.date() - published.date()).days),
                heat_score=12.0,
                evidence=[evidence],
                tags=["公司公告", industry_theme, announcement_type],
            ))
        return result

    def announcements(self, date_value: date) -> pd.DataFrame:
        ak = self._ak()
        return ak.stock_notice_report(symbol="全部", date=date_value.strftime("%Y%m%d"))

    def dragon_tiger(self, start: date, end: date) -> pd.DataFrame:
        ak = self._ak()
        return ak.stock_lhb_detail_em(
            start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")
        )

    def _industry_rows(self, frame: pd.DataFrame) -> pd.DataFrame:
        if not self.announcement_keywords:
            return frame
        titles = self._text_column(frame, "公告标题")
        companies = self._text_column(frame, "名称")
        event_text = pd.Series(
            (
                self._event_text(title, company)
                for title, company in zip(titles, companies, strict=False)
            ),
            index=frame.index,
            dtype="object",
        )
        matched = event_text.map(self._matched_industry_keyword)
        result = frame[matched.astype(bool)].copy()
        result["_industry_keyword"] = matched[matched.astype(bool)]
        result["_industry_relevance"] = 3
        return result

    @staticmethod
    def _text_column(frame: pd.DataFrame, column: str) -> pd.Series:
        if column not in frame.columns:
            return pd.Series("", index=frame.index, dtype="object")
        return frame[column].fillna("").astype(str)

    @staticmethod
    def _event_text(title: str, company: str) -> str:
        value = str(title or "").strip()
        # Eastmoney titles normally start with "公司简称:".  Remove that and
        # any leading full legal entity name so keywords inside a company name
        # do not turn routine dividends or articles of association into an AI
        # industry event.
        company_name = str(company or "").strip()
        if ":" in value or "：" in value:
            prefix, remainder = re.split(r"[:：]", value, maxsplit=1)
            if company_name and company_name.casefold() in prefix.casefold():
                value = remainder.strip()
        if company_name and value.startswith(company_name):
            value = value[len(company_name):].lstrip("：: ")
        value = re.sub(
            r"^[^:：]{0,120}?(?:集团股份有限公司|股份有限公司|有限责任公司|有限公司)",
            "",
            value,
        ).lstrip("：: ")
        return value

    def _matched_industry_keyword(self, value: str) -> str:
        for keyword in self.announcement_keywords:
            contextual_pattern = _AMBIGUOUS_KEYWORD_PATTERNS.get(keyword)
            if contextual_pattern is not None:
                if contextual_pattern.search(value):
                    return keyword
                continue
            if keyword.isascii():
                if re.search(
                    rf"(?<![A-Za-z]){re.escape(keyword)}(?![A-Za-z])",
                    value,
                    flags=re.IGNORECASE,
                ):
                    return keyword
            elif keyword.casefold() in value.casefold():
                return keyword
        return ""

    @staticmethod
    def _market_symbol(symbol: str) -> str:
        value = str(symbol).strip().upper()
        code, _, suffix = value.partition(".")
        code = code.zfill(6)
        if suffix in {"SH", "SSE"}:
            return f"sh{code}"
        if suffix in {"SZ", "SZSE"}:
            return f"sz{code}"
        if suffix in {"BJ", "BSE"}:
            return f"bj{code}"
        if code.startswith(("4", "8")):
            return f"bj{code}"
        if code.startswith(("5", "6", "9")):
            return f"sh{code}"
        return f"sz{code}"

    @staticmethod
    def _json_value(value: Any) -> Any:
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        return str(value)
