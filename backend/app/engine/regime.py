"""Indian market regime detection engine (trend, volatility, VIX, and breadth)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from app.core.models import RegimeState


def detect_market_regime(
    returns_df: pd.DataFrame,
    prices_df: pd.DataFrame,
    india_vix: float = 13.8,
) -> RegimeState:
    """Classify current Indian market regime to dynamically tilt exposure and strategy bias."""
    nifty_col = "NIFTY50" if "NIFTY50" in prices_df.columns else prices_df.columns[0]
    nifty_px = prices_df[nifty_col].dropna()
    nifty_ret = returns_df[nifty_col].dropna()

    nifty_level = float(nifty_px.iloc[-1])
    ema20 = float(nifty_px.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(nifty_px.ewm(span=50, adjust=False).mean().iloc[-1])
    trend_pct = (ema20 / max(ema50, 1e-9) - 1.0) * 100.0

    rv_20 = float(nifty_ret.tail(20).std() * np.sqrt(252) * 100.0) if len(nifty_ret) >= 5 else 15.0

    # Market breadth: % of tracked symbols trading above their 20-day EMA
    above = 0
    total = 0
    for col in prices_df.columns:
        if col in ("NIFTY50", "BANKNIFTY", "LIQUIDBEES", "GOLDBEES"):
            continue
        series = prices_df[col].dropna()
        if len(series) >= 20:
            total += 1
            if float(series.iloc[-1]) > float(series.ewm(span=20, adjust=False).mean().iloc[-1]):
                above += 1
    breadth_pct = (above / max(total, 1)) * 100.0

    # Classification logic
    if trend_pct > 0.6 and rv_20 < 19.0 and india_vix < 18.0 and breadth_pct >= 50.0:
        label = "LOW_VOL_BULL"
        display = "Low-Vol Bull Expansion"
        conf = min(94.0, 62.0 + abs(trend_pct) * 7.0 + (breadth_pct - 50.0) * 0.4)
        exp = 90.0
        bias = "Momentum + Trend Following + Short Index Puts"
        desc = "Constructive trend with contained India VIX and supportive NSE breadth."
    elif trend_pct > 0.3 and (rv_20 >= 19.0 or india_vix >= 18.0):
        label = "HIGH_VOL_BULL"
        display = "High-Vol Bull Rally"
        conf = min(88.0, 58.0 + abs(trend_pct) * 6.0)
        exp = 70.0
        bias = "Selective Breakout + Defined-Risk Call Spreads"
        desc = "Uptrend intact but elevated volatility warrants tighter position sizing and hedges."
    elif trend_pct < -0.6 and (breadth_pct < 45.0 or india_vix >= 19.0):
        label = "RISK_OFF_BEAR"
        display = "Risk-Off Defensive"
        conf = min(93.0, 60.0 + abs(trend_pct) * 7.5)
        exp = 35.0
        bias = "Capital Preservation + Gold/Liquid Hedges + Mean-Rev Shorts"
        desc = "Negative trend slope and weakening breadth; prioritize drawdown protection."
    else:
        label = "SIDEWAYS_MEAN_REV"
        display = "Range-Bound Mean Reversion"
        conf = 72.0
        exp = 60.0
        bias = "RSI Mean Reversion + Iron Condors / Theta Harvest"
        desc = "Mixed trend and neutral breadth; avoid chasing breakouts and harvest mean-reversion edges."

    return RegimeState(
        label=label,
        display_name=display,
        confidence_pct=round(conf, 1),
        nifty_level=round(nifty_level, 2),
        nifty_trend_20_50_pct=round(trend_pct, 2),
        realized_vol_20d_pct=round(rv_20, 2),
        india_vix=round(india_vix, 2),
        market_breadth_pct=round(breadth_pct, 1),
        recommended_exposure_pct=exp,
        strategy_bias=bias,
        description=desc,
    )
