from __future__ import annotations

import json
from datetime import date, timedelta

from app.core.config import AppConfig
from app.core.database import Database
from app.data.base import DataSourceError
from app.data.registry import DataSourceRegistry
from app.domain.models import Position, PositionBook, ResearchReport


class PortfolioService:
    def __init__(self, config: AppConfig, db: Database,
                 data_sources: DataSourceRegistry | None = None) -> None:
        self.config = config
        self.db = db
        self.data_sources = data_sources

    def add_from_report(self, report: ResearchReport, quantity: int, price: float,
                        human_confirmed: bool, book: PositionBook = PositionBook.PAPER) -> int:
        if not human_confirmed:
            raise ValueError("必须人工确认后才能写入模拟组合")
        if not bool(self.config.get("safety.paper_trading_only", True)):
            raise ValueError("本工程只实现模拟盘账本")
        candidate_row = self.db.fetch_one(
            """
            SELECT c.id, s.theme FROM candidates c
            LEFT JOIN signals s ON s.id=c.signal_id WHERE c.id=?
            """,
            (report.candidate_id,),
        ) if report.candidate_id is not None else None
        benchmark_symbol = str(self.config.get("backtest.benchmark_symbol", "000300.SH"))
        benchmark_price = self._latest_price(benchmark_symbol, required=False)
        return self.db.add_position(Position(
            book=book,
            symbol=report.symbol,
            company=report.title,
            quantity=quantity,
            entry_price=price,
            current_price=price,
            stop_price=report.stop_price,
            thesis=report.thesis,
            source_decision_id=report.id,
            source_candidate_id=report.candidate_id,
            theme=str((candidate_row or {}).get("theme") or ""),
            weight_key="industry_chain",
            benchmark_symbol=benchmark_symbol,
            entry_benchmark_price=benchmark_price,
        ))

    def sync_shadow_candidates(self, candidate_ids: list[int] | None = None) -> dict[str, object]:
        """Ensure every filtered candidate has an auditable shadow position."""
        sql = """
            SELECT c.*, s.theme FROM candidates c
            LEFT JOIN signals s ON s.id=c.signal_id
            WHERE c.status NOT LIKE '产业埋伏池%'
        """
        params: tuple = ()
        if candidate_ids:
            placeholders = ",".join("?" for _ in candidate_ids)
            sql += f" AND c.id IN ({placeholders})"
            params = tuple(candidate_ids)
        sql += " ORDER BY c.total_score DESC"
        rows = self.db.fetch_all(sql, params)
        created = 0
        skipped = 0
        errors: dict[str, str] = {}
        benchmark_symbol = str(self.config.get("backtest.benchmark_symbol", "000300.SH"))
        try:
            benchmark_price = self._latest_price(benchmark_symbol, required=True)
        except Exception as exc:
            benchmark_price = None
            errors[benchmark_symbol] = str(exc)
        for row in rows:
            candidate_id = int(row["id"])
            if self.db.find_open_position(
                PositionBook.SHADOW.value, candidate_id=candidate_id
            ) or self.db.find_open_position(
                PositionBook.SHADOW.value, symbol=str(row["symbol"])
            ):
                skipped += 1
                continue
            try:
                entry_price = self._latest_price(str(row["symbol"]), required=True)
                if benchmark_price is None:
                    raise DataSourceError("缺少基准行情，不能建立可比较的影子组合")
                candidate = dict(row)
                candidate["gates"] = json.loads(candidate.get("gates_json") or "[]")
                self.db.add_position(Position(
                    book=PositionBook.SHADOW,
                    symbol=str(row["symbol"]),
                    company=str(row["company"]),
                    quantity=1,
                    entry_price=entry_price,
                    current_price=entry_price,
                    thesis=f"自动影子组合：{row['status']}；{row['thesis']}",
                    source_candidate_id=candidate_id,
                    theme=str(row.get("theme") or row["industry"]),
                    weight_key=self._weight_key(candidate),
                    benchmark_symbol=benchmark_symbol,
                    entry_benchmark_price=benchmark_price,
                ))
                created += 1
            except Exception as exc:
                errors[str(row["symbol"])] = str(exc)
        return {"created": created, "skipped": skipped, "errors": errors}

    def _market_source(self):
        if self.data_sources is None:
            raise DataSourceError("组合服务没有配置行情源")
        if self.config.demo_mode:
            return self.data_sources.get("mock")
        for name in ("tushare", "akshare"):
            cfg = self.config.sources.get("sources", {}).get(name) or {}
            if cfg.get("enabled", False):
                return self.data_sources.get(name)
        raise DataSourceError(
            "非 DEMO 模式未配置真实行情源，影子组合不会使用 Mock 行情。"
        )

    def _latest_price(self, symbol: str, required: bool) -> float | None:
        try:
            frame = self._market_source().price_history(
                symbol, date.today() - timedelta(days=45), date.today()
            )
            if frame.empty or "close" not in frame:
                raise DataSourceError(f"{symbol} 没有可用收盘价")
            return float(frame.sort_values("date").iloc[-1]["close"])
        except Exception:
            if required:
                raise
            return None

    @staticmethod
    def _weight_key(candidate: dict) -> str:
        gate_map = {
            "未来确认时刻": "confirmation_clarity",
            "主题未过热": "crowding_inverse",
            "120日低位区": "price_location",
        }
        for gate in candidate.get("gates", []):
            if not bool(gate.get("passed")):
                return gate_map.get(str(gate.get("name")), "industry_chain")
        return "industry_chain"

    def seed_demo(self) -> None:
        if not self.db.list_positions(PositionBook.PAPER.value):
            self.db.add_position(Position(
                book=PositionBook.PAPER, symbol="D004", company="演示·消费D",
                quantity=500, entry_price=10.20, current_price=10.46, stop_price=9.55,
                thesis="纯演示模拟仓：注销式回购等待股东大会确认。",
                theme="注销式回购", weight_key="industry_chain",
            ))
        if not self.db.list_positions(PositionBook.SHADOW.value):
            self.db.add_position(Position(
                book=PositionBook.SHADOW, symbol="D003", company="演示·机器人C",
                quantity=1, entry_price=12.00, current_price=10.92, stop_price=None,
                thesis="影子组合：因过热未入选，用于评估过滤器是否错杀。",
                theme="机器人热点", weight_key="crowding_inverse",
            ))
