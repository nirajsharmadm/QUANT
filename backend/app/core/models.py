"""Strongly-typed domain models for instruments, orders, signals, risk, and regimes."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Segment(str, Enum):
    EQ_DELIVERY = "EQ_DELIVERY"
    EQ_INTRADAY = "EQ_INTRADAY"
    FUT = "FUT"
    OPT = "OPT"
    ETF = "ETF"
    COMM = "COMM"
    BOND = "BOND"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class InstrumentSpec(BaseModel):
    symbol: str
    yahoo_symbol: str
    name: str
    exchange: str = "NSE"
    segment: Segment = Segment.EQ_DELIVERY
    sector: str
    lot_size: int = 1
    beta_prior: float = 1.0
    annual_vol_prior: float = 0.22
    annual_drift_prior: float = 0.14
    base_price: float = 1000.0
    is_benchmark: bool = False
    is_hedge: bool = False
    market: str = "IN"
    currency: str = "INR"
    factor_tilts: Dict[str, float] = Field(default_factory=dict)


class Quote(BaseModel):
    symbol: str
    ltp: float
    prev_close: float
    open: float
    high: float
    low: float
    volume: int
    change: float
    change_pct: float
    timestamp: str = Field(default_factory=utc_now_iso)
    source: str = "calibrated_sim"


class Position(BaseModel):
    symbol: str
    name: str
    sector: str
    segment: Segment
    quantity: int
    avg_price: float
    ltp: float
    market_value: float
    weight_pct: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    day_pnl: float
    beta: float = 1.0
    component_var_pct: float = 0.0
    stop_loss: Optional[float] = None
    target: Optional[float] = None


class CostBreakdown(BaseModel):
    turnover: float
    brokerage: float
    stt: float
    exchange_txn: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    dp_charges: float = 0.0
    slippage: float
    total_charges: float
    total_bps: float


class RiskCheckItem(BaseModel):
    rule: str
    passed: bool
    detail: str
    severity: str = "INFO"  # INFO | WARN | BLOCK


class Order(BaseModel):
    order_id: str
    symbol: str
    side: Side
    segment: Segment
    quantity: int
    order_type: OrderType = OrderType.MARKET
    price: float
    estimated_value: float
    status: OrderStatus
    rationale: str = ""
    source_signal_id: Optional[str] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    cost_breakdown: Optional[CostBreakdown] = None
    risk_checks: List[RiskCheckItem] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    rejection_reason: Optional[str] = None


class Signal(BaseModel):
    signal_id: str
    symbol: str
    name: str
    sector: str
    segment: Segment
    action: str  # STRONG_BUY | BUY | HOLD | TRIM | SHORT/HEDGE
    horizon: str  # Intraday | Swing | Positional
    composite_score: float  # 0..100
    momentum_score: float
    mean_reversion_score: float
    trend_score: float
    quality_vol_score: float
    ltp: float
    entry: float
    stop_loss: float
    target: float
    risk_reward: float
    rsi_14: float
    atr_14: float
    z_score_20: float
    suggested_qty: int
    confidence_pct: float
    regime_aligned: bool
    rationale: str
    conviction_tier: str = "B_HOLD"  # A+_TRIGGER | A_WATCH | B_HOLD | FILTERED_OUT
    gates_passed: int = 0
    gates_total: int = 7
    win_prob_pct: float = 50.0
    expected_value_inr: float = 0.0
    estimated_cost_inr: float = 0.0
    target_after_cost_inr: float = 0.0
    risk_inr: float = 0.0
    affordable_10k: bool = True
    supertrend_dir: str = "BULL"
    adx_14: float = 20.0
    macd_hist: float = 0.0
    whatsapp_trigger: bool = False
    filter_reasons: List[str] = Field(default_factory=list)
    earnings_days_away: Optional[int] = None
    earnings_safe: bool = True
    pe_ratio: Optional[float] = None
    roe_pct: Optional[float] = None
    timestamp: str = Field(default_factory=utc_now_iso)


class RegimeState(BaseModel):
    label: str  # LOW_VOL_BULL | HIGH_VOL_BULL | SIDEWAYS_MEAN_REV | RISK_OFF_BEAR
    display_name: str
    confidence_pct: float
    nifty_level: float
    nifty_trend_20_50_pct: float
    realized_vol_20d_pct: float
    india_vix: float
    market_breadth_pct: float
    recommended_exposure_pct: float
    strategy_bias: str
    description: str


class StressScenarioResult(BaseModel):
    id: str
    name: str
    category: str  # Historical | Macro | Volatility | Trade / Tariffs | Geopolitics | Political | Credit
    description: str
    nifty_shock_pct: float
    vix_shock_pts: float
    rate_shock_bps: float
    portfolio_impact_inr: float
    portfolio_impact_pct: float
    worst_position: str
    worst_position_impact_inr: float
    best_hedge: str
    best_hedge_impact_inr: float
    survival_status: str  # PASS | BREACH | WARNING
    probability_tier: str = "Medium"
    duration_est: str = "2–6 Weeks"
    affected_sectors: List[str] = Field(default_factory=list)
    beneficiary_sectors: List[str] = Field(default_factory=list)
    historical_analog: str = ""
    playbook: str = ""


class RiskSnapshot(BaseModel):
    nav_inr: float
    cash_inr: float
    invested_inr: float
    gross_exposure_pct: float
    realized_pnl_inr: float
    unrealized_pnl_inr: float
    total_pnl_inr: float
    total_pnl_pct: float
    day_pnl_inr: float
    day_pnl_pct: float
    var_95_1d_inr: float
    var_95_1d_pct: float
    var_99_1d_inr: float
    var_99_1d_pct: float
    var_99_mc_inr: float
    var_99_mc_pct: float
    cvar_99_1d_inr: float
    cvar_99_1d_pct: float
    var_99_10d_inr: float
    portfolio_vol_ann_pct: float
    portfolio_beta: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown_pct: float
    current_drawdown_pct: float
    diversification_ratio: float
    sector_exposures: Dict[str, float]
    factor_exposures: Dict[str, float]
    circuit_breaker_triggered: bool
    alerts: List[str] = Field(default_factory=list)


class AlertItem(BaseModel):
    id: str
    level: str  # CRITICAL | WARNING | OPPORTUNITY | INFO
    title: str
    message: str
    symbol: Optional[str] = None
    timestamp: str = Field(default_factory=utc_now_iso)
