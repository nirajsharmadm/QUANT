"""Multi-factor alpha signal engine (Momentum + Mean Reversion + Trend + Quality/Low-Vol)."""

from __future__ import annotations

from typing import Dict, List
import numpy as np
import pandas as pd

from app.core.config import RiskConfig
from app.core.models import Quote, RegimeState, Signal
from app.core.universe import UNIVERSE_BY_SYMBOL, TRADABLE_SYMBOLS


def _compute_rsi(close: pd.Series, period: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain.iloc[-1] / max(float(loss.iloc[-1]), 1e-9)
    return float(100.0 - (100.0 / (1.0 + rs)))


def generate_signals(
    prices_df: pd.DataFrame,
    ohlc_history: Dict[str, pd.DataFrame],
    quotes: Dict[str, Quote],
    regime: RegimeState,
    nav_inr: float,
    config: RiskConfig,
) -> List[Signal]:
    """Score every tradable Indian instrument and emit risk-sized actionable trade ideas."""
    signals: List[Signal] = []

    for sym in TRADABLE_SYMBOLS:
        spec = UNIVERSE_BY_SYMBOL[sym]
        if sym not in prices_df.columns or sym not in quotes:
            continue
        close = prices_df[sym].dropna()
        if len(close) < 60:
            continue

        ltp = float(quotes[sym].ltp)
        ret_20 = float(close.iloc[-1] / close.iloc[-21] - 1.0)
        ret_60 = float(close.iloc[-1] / close.iloc[-61] - 1.0)

        ema12 = float(close.ewm(span=12, adjust=False).mean().iloc[-1])
        ema26 = float(close.ewm(span=26, adjust=False).mean().iloc[-1])
        ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])

        rsi = _compute_rsi(close, 14)
        sma20 = float(close.tail(20).mean())
        std20 = float(close.tail(20).std())
        z_score = (ltp - sma20) / max(std20, 1e-9)

        # ATR-14 proxy from OHLC
        ohlc = ohlc_history.get(sym)
        if ohlc is not None and len(ohlc) >= 15:
            tr = pd.concat(
                [
                    ohlc["high"] - ohlc["low"],
                    (ohlc["high"] - ohlc["close"].shift(1)).abs(),
                    (ohlc["low"] - ohlc["close"].shift(1)).abs(),
                ],
                axis=1,
            ).max(axis=1)
            atr = float(tr.tail(14).mean())
        else:
            atr = ltp * 0.018

        ann_vol = float(close.pct_change().dropna().tail(60).std() * np.sqrt(252))

        # Sub-scores (0..100)
        momentum_score = float(np.clip(50.0 + (0.6 * ret_20 + 0.4 * ret_60) * 180.0, 5.0, 98.0))
        trend_spread = ((ema12 / max(ema26, 1e-9)) - 1.0) * 0.65 + ((ema26 / max(ema50, 1e-9)) - 1.0) * 0.35
        trend_score = float(np.clip(50.0 + trend_spread * 700.0, 5.0, 98.0))

        # Mean-reversion favors slightly pulled-back RSI / negative Z-score in uptrends
        mr_score = float(np.clip(55.0 - z_score * 16.0 - (rsi - 50.0) * 0.45, 5.0, 98.0))
        quality_vol_score = float(np.clip(85.0 - ann_vol * 160.0 + spec.factor_tilts.get("quality", 0.0) * 20.0, 10.0, 98.0))

        # Regime-aware composite weighting
        if regime.label == "LOW_VOL_BULL":
            composite = 0.35 * momentum_score + 0.30 * trend_score + 0.15 * mr_score + 0.20 * quality_vol_score
        elif regime.label == "RISK_OFF_BEAR":
            composite = 0.15 * momentum_score + 0.20 * trend_score + 0.25 * mr_score + 0.40 * quality_vol_score
            if spec.is_hedge:
                composite = min(96.0, composite + 18.0)
        elif regime.label == "SIDEWAYS_MEAN_REV":
            composite = 0.20 * momentum_score + 0.20 * trend_score + 0.40 * mr_score + 0.20 * quality_vol_score
        else:
            composite = 0.28 * momentum_score + 0.27 * trend_score + 0.20 * mr_score + 0.25 * quality_vol_score

        composite = round(float(np.clip(composite, 0.0, 99.0)), 1)

        if composite >= 72.0:
            action = "STRONG_BUY"
        elif composite >= 58.0:
            action = "BUY"
        elif composite >= 42.0:
            action = "HOLD"
        elif composite >= 30.0:
            action = "TRIM"
        else:
            action = "AVOID"

        horizon = "Positional" if spec.is_hedge or ann_vol < 0.18 else ("Swing" if ann_vol < 0.27 else "Intraday")
        stop_dist = max(atr * 1.6, ltp * 0.015)
        target_dist = stop_dist * (2.2 if action in ("STRONG_BUY", "BUY") else 1.6)
        stop_loss = round(max(0.05, ltp - stop_dist), 2)
        target = round(ltp + target_dist, 2)
        rr = round(target_dist / max(stop_dist, 1e-9), 2)

        # Volatility / risk-per-trade position sizing, capped by single-position limit
        risk_budget_inr = nav_inr * (config.default_risk_per_trade_pct / 100.0)
        qty_by_risk = int(risk_budget_inr / max(stop_dist, 1e-6))
        max_notional = nav_inr * (config.max_single_position_pct / 100.0) * 0.85
        qty_by_cap = int(max_notional / max(ltp, 1e-6))
        suggested_qty = max(1, min(qty_by_risk, qty_by_cap)) if action in ("STRONG_BUY", "BUY") else 0

        regime_aligned = (
            (regime.label in ("LOW_VOL_BULL", "HIGH_VOL_BULL") and action in ("STRONG_BUY", "BUY") and not spec.is_hedge)
            or (regime.label == "RISK_OFF_BEAR" and (spec.is_hedge or spec.beta_prior < 0.85))
            or (regime.label == "SIDEWAYS_MEAN_REV" and 32 <= rsi <= 68)
        )

        confidence = round(float(np.clip(50.0 + abs(composite - 50.0) * 0.9 + (4.0 if regime_aligned else -4.0), 40.0, 95.0)), 1)

        if spec.is_hedge and action in ("STRONG_BUY", "BUY"):
            rationale = f"Defensive hedge bid ({regime.display_name}); low beta {spec.beta_prior:.2f} cushions tail risk."
        elif action in ("STRONG_BUY", "BUY"):
            rationale = f"EMA12/26 trend positive, RSI {rsi:.1f}, Z-score {z_score:+.2f}; aligned with {regime.display_name}."
        elif action == "HOLD":
            rationale = f"Balanced factors (RSI {rsi:.1f}, vol {ann_vol*100:.1f}%); maintain existing exposure."
        else:
            rationale = f"Weakening momentum/trend score ({momentum_score:.0f}/{trend_score:.0f}); trim risk or tighten stop."

        signals.append(
            Signal(
                signal_id=f"SIG-{sym}",
                symbol=sym,
                name=spec.name,
                sector=spec.sector,
                segment=spec.segment,
                action=action,
                horizon=horizon,
                composite_score=composite,
                momentum_score=round(momentum_score, 1),
                mean_reversion_score=round(mr_score, 1),
                trend_score=round(trend_score, 1),
                quality_vol_score=round(quality_vol_score, 1),
                ltp=round(ltp, 2),
                entry=round(ltp, 2),
                stop_loss=stop_loss,
                target=target,
                risk_reward=rr,
                rsi_14=round(rsi, 1),
                atr_14=round(atr, 2),
                z_score_20=round(z_score, 2),
                suggested_qty=suggested_qty,
                confidence_pct=confidence,
                regime_aligned=regime_aligned,
                rationale=rationale,
            )
        )

    signals.sort(key=lambda s: s.composite_score, reverse=True)
    return signals
