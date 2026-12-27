"""Runtime configuration & risk limit settings for QUANT terminal."""

from __future__ import annotations

import os
from pydantic import BaseModel, Field


class RiskConfig(BaseModel):
    """Configurable capital & Aladdin-style pre-trade / portfolio risk limits."""

    initial_capital_inr: float = Field(default=1_000_000.0, gt=0)
    mode: str = Field(default="paper", description="paper | semi_auto | signal_only")
    data_provider: str = Field(default="auto", description="auto | synthetic | kite | dhan | angel | upstox | fyers")
    risk_free_rate: float = Field(default=0.0675, ge=0.0, le=0.25, description="Annual India 10Y G-Sec / T-Bill proxy")

    # Circuit breakers & concentration caps
    max_daily_loss_pct: float = Field(default=2.0, gt=0.0, le=20.0)
    max_drawdown_limit_pct: float = Field(default=10.0, gt=0.0, le=50.0)
    max_single_position_pct: float = Field(default=20.0, gt=1.0, le=100.0)
    max_sector_exposure_pct: float = Field(default=35.0, gt=5.0, le=100.0)
    max_portfolio_var_99_pct: float = Field(default=4.5, gt=0.2, le=25.0)
    default_risk_per_trade_pct: float = Field(default=1.0, gt=0.1, le=5.0)
    slippage_bps: float = Field(default=3.0, ge=0.0, le=50.0)
    require_approval: bool = Field(default=True, description="Semi-automated 1-click confirmation gate")

    @classmethod
    def from_env(cls) -> "RiskConfig":
        return cls(
            initial_capital_inr=float(os.getenv("INITIAL_CAPITAL_INR", "1000000")),
            mode=os.getenv("QUANT_MODE", "paper"),
            data_provider=os.getenv("DATA_PROVIDER", "auto"),
            risk_free_rate=float(os.getenv("RISK_FREE_RATE_PCT", "6.75")) / 100.0,
            max_daily_loss_pct=float(os.getenv("MAX_DAILY_LOSS_PCT", "2.0")),
            max_drawdown_limit_pct=float(os.getenv("MAX_DRAWDOWN_LIMIT_PCT", "10.0")),
            max_single_position_pct=float(os.getenv("MAX_SINGLE_POSITION_PCT", "20.0")),
            max_sector_exposure_pct=float(os.getenv("MAX_SECTOR_EXPOSURE_PCT", "35.0")),
        )
