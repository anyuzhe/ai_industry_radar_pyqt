from __future__ import annotations

from dataclasses import dataclass

from app.core.config import AppConfig, load_config
from app.core.database import Database
from app.core.logging_config import configure_logging
from app.data.registry import DataSourceRegistry
from app.llm.registry import LLMRegistry
from app.orchestration.pipeline import PipelineEngine
from app.orchestration.scheduler import ScanPlanner
from app.services.automatic_scan_service import AutomaticScanService
from app.services.backtest_service import BacktestService
from app.services.health_service import HealthService
from app.services.learning_service import LearningService
from app.services.performance_service import PerformanceLearningService
from app.services.portfolio_service import PortfolioService
from app.services.report_export import ReportExporter
from app.services.signal_service import SignalService


@dataclass
class AppContext:
    config: AppConfig
    db: Database
    llm: LLMRegistry
    data_sources: DataSourceRegistry
    signals: SignalService
    pipeline: PipelineEngine
    backtests: BacktestService
    portfolio: PortfolioService
    learning: LearningService
    performance: PerformanceLearningService
    automatic_scans: AutomaticScanService
    health: HealthService
    exporter: ReportExporter
    planner: ScanPlanner


def create_context(override_config: str | None = None, seed_demo: bool = True) -> AppContext:
    config = load_config(override_config)
    configure_logging(config.path("app.log_dir", "logs"))
    db = Database(config.database_path)
    db.initialize()
    llm = LLMRegistry(config)
    sources = DataSourceRegistry(config)
    signals = SignalService(config, db, sources)
    pipeline = PipelineEngine(config, db, llm, sources)
    backtests = BacktestService(config, db, sources)
    learning = LearningService(db, config)
    portfolio = PortfolioService(config, db, sources)
    performance = PerformanceLearningService(config, db, sources, learning)
    signals.set_candidate_observer(portfolio.sync_shadow_candidates)
    automatic_scans = AutomaticScanService(
        config, db, signals, pipeline, portfolio, performance
    )
    health = HealthService(config, db, sources, llm)
    exporter = ReportExporter(config, db)
    planner = ScanPlanner(config)
    context = AppContext(
        config=config, db=db, llm=llm, data_sources=sources, signals=signals,
        pipeline=pipeline, backtests=backtests, portfolio=portfolio,
        learning=learning, performance=performance, health=health,
        automatic_scans=automatic_scans, exporter=exporter, planner=planner,
    )
    if seed_demo and config.demo_mode:
        signals.ingest_demo()
        portfolio.seed_demo()
        learning.seed_demo()
        health.refresh_sources()
    return context
