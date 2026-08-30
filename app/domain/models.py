from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class StringEnum(str, Enum):
    """String-valued Enum that preserves value-based string conversion."""

    def __str__(self) -> str:
        return self.value


class SourceKind(StringEnum):
    OFFICIAL = "official"
    ANNOUNCEMENT = "announcement"
    NEWS = "news"
    SOCIAL = "social"
    RESEARCH = "research"
    MARKET = "market"
    LOCAL = "local"


class SignalStatus(StringEnum):
    NEW = "新信号"
    SCREENED = "已筛选"
    WATCH = "观察池"
    DEEP_RESEARCH = "深研"
    REJECTED = "否决"
    ARCHIVED = "归档"


class DecisionLabel(StringEnum):
    BUY_CANDIDATE = "买入候选"
    WATCH = "观望"
    REJECT = "否决"


class AgentStatus(StringEnum):
    PENDING = "等待"
    RUNNING = "运行中"
    SUCCESS = "完成"
    SKIPPED = "跳过"
    FAILED = "失败"


class PositionBook(StringEnum):
    PAPER = "paper"
    SHADOW = "shadow"


class Evidence(BaseModel):
    id: int | None = None
    signal_id: int | None = None
    source_name: str
    source_kind: SourceKind = SourceKind.NEWS
    title: str
    url: str = ""
    published_at: datetime
    captured_at: datetime = Field(default_factory=datetime.now)
    official: bool = False
    independent_group: str = ""
    excerpt: str = ""
    quality_score: float = Field(default=0.7, ge=0.0, le=1.0)
    raw: dict[str, Any] = Field(default_factory=dict)


class Signal(BaseModel):
    id: int | None = None
    title: str
    theme: str
    summary: str = ""
    symbol: str = ""
    company: str = ""
    captured_at: datetime = Field(default_factory=datetime.now)
    status: SignalStatus = SignalStatus.NEW
    source_count: int = 0
    platform_count: int = 0
    theme_age_days: int = 0
    heat_score: float = Field(default=0.0, ge=0.0, le=100.0)
    crowding_score: float = Field(default=0.0, ge=0.0, le=100.0)
    independence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    evidence: list[Evidence] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class AmbushGate(BaseModel):
    name: str
    passed: bool
    value: str
    reason: str


class Candidate(BaseModel):
    id: int | None = None
    signal_id: int | None = None
    symbol: str
    company: str
    industry: str
    thesis: str
    confirmation_date: date
    confirmation_type: str
    price_percentile_120d: float = Field(ge=0.0, le=100.0)
    theme_heat: float = Field(ge=0.0, le=100.0)
    financial_inflection_score: float = Field(ge=0.0, le=100.0)
    industry_chain_score: float = Field(ge=0.0, le=100.0)
    evidence_quality_score: float = Field(ge=0.0, le=100.0)
    crowding_score: float = Field(ge=0.0, le=100.0)
    gates: list[AmbushGate] = Field(default_factory=list)
    total_score: float = Field(default=0.0, ge=0.0, le=100.0)
    status: str = "待评估"
    created_at: datetime = Field(default_factory=datetime.now)


class AgentDefinition(BaseModel):
    id: str
    order: int
    name: str
    layer: str
    route: str
    purpose: str
    output_schema: str
    budget_cny: float = 0.0
    requires: list[str] = Field(default_factory=list)


class AgentRun(BaseModel):
    id: int | None = None
    pipeline_run_id: str
    agent_id: str
    agent_name: str
    layer: str
    status: AgentStatus = AgentStatus.PENDING
    route: str
    provider: str = ""
    model: str = ""
    started_at: datetime | None = None
    ended_at: datetime | None = None
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_cny: float = 0.0
    summary: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    error: str = ""


class ResearchReport(BaseModel):
    id: int | None = None
    pipeline_run_id: str
    candidate_id: int | None = None
    symbol: str
    title: str
    thesis: str
    evidence_summary: str
    bull_case: list[str] = Field(default_factory=list)
    bear_case: list[str] = Field(default_factory=list)
    falsifiers: list[str] = Field(default_factory=list)
    confirmation_date: date | None = None
    decision: DecisionLabel = DecisionLabel.WATCH
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    entry_low: float | None = None
    entry_high: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    position_pct: float = 0.0
    risk_reward_ratio: float = 0.0
    final_review: str = ""
    created_at: datetime = Field(default_factory=datetime.now)
    content: dict[str, Any] = Field(default_factory=dict)


class Position(BaseModel):
    id: int | None = None
    book: PositionBook = PositionBook.PAPER
    symbol: str
    company: str
    quantity: int = Field(gt=0)
    entry_price: float = Field(gt=0)
    current_price: float = Field(gt=0)
    stop_price: float | None = None
    opened_at: datetime = Field(default_factory=datetime.now)
    closed_at: datetime | None = None
    thesis: str = ""
    source_decision_id: int | None = None
    source_candidate_id: int | None = None
    theme: str = ""
    weight_key: str = ""
    benchmark_symbol: str = "000300.SH"
    entry_benchmark_price: float | None = None

    @property
    def market_value(self) -> float:
        return self.quantity * self.current_price

    @property
    def pnl(self) -> float:
        return self.quantity * (self.current_price - self.entry_price)

    @property
    def pnl_pct(self) -> float:
        return (self.current_price / self.entry_price - 1.0) * 100.0


class ConfirmationItem(BaseModel):
    id: int | None = None
    candidate_id: int | None = None
    symbol: str
    title: str
    due_date: date
    evidence_required: str
    status: str = "待验证"
    result: str = ""
    created_at: datetime = Field(default_factory=datetime.now)


class LearningEvent(BaseModel):
    id: int | None = None
    event_type: str
    symbol: str
    theme: str
    observed_return_pct: float
    benchmark_return_pct: float
    weight_key: str
    weight_delta: float
    reason: str
    created_at: datetime = Field(default_factory=datetime.now)


class BacktestSpec(BaseModel):
    event_type: str
    holding_days: int = Field(default=10, ge=1, le=250)
    benchmark_symbol: str = "000300.SH"
    entry_rule: str = "next_open"
    commission_bps: float = 3.0
    stamp_duty_bps_sell: float = 5.0
    slippage_bps_each_side: float = 5.0
    minimum_commission_cny: float = 5.0


class BacktestResult(BaseModel):
    name: str
    samples: int
    holding_days: int
    win_rate_vs_benchmark: float
    mean_return_pct: float
    median_return_pct: float
    mean_excess_pct: float
    median_excess_pct: float
    max_drawdown_pct: float
    equity_curve: list[float]
    benchmark_curve: list[float]
    notes: list[str] = Field(default_factory=list)


class PipelineEvent(BaseModel):
    pipeline_run_id: str
    agent_id: str
    agent_name: str
    status: AgentStatus
    message: str
    progress: int = Field(ge=0, le=100)
    timestamp: datetime = Field(default_factory=datetime.now)


class LLMMessage(BaseModel):
    role: str
    content: str
    image_path: str | None = None


class LLMRequest(BaseModel):
    messages: list[LLMMessage]
    system_prompt: str = ""
    response_schema: dict[str, Any] = Field(default_factory=dict)
    temperature: float = 0.2
    max_output_tokens: int = 3000
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    text: str
    json_data: dict[str, Any] = Field(default_factory=dict)
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost_cny: float = 0.0
    raw: dict[str, Any] = Field(default_factory=dict)

    @field_validator("text")
    @classmethod
    def text_not_none(cls, value: str) -> str:
        return value or ""
