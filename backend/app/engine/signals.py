"""Multi-factor alpha signal engine with 7-Gate High-Conviction Profitability Filter & Cost-Adjusted EV."""

from __future__ import annotations

from typing import Dict, List
import numpy as np
import pandas as pd

from app.adapters.indian_costs import calculate_indian_costs
from app.core.config import RiskConfig
from app.core.models import Quote, RegimeState, Side, Signal
from app.core.universe import TRADABLE_SYMBOLS, UNIVERSE_BY_SYMBOL
from app.engine.indicators import compute_full_indicators


def _compute_rsi(close: pd.Series, period: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain.iloc[-1] / max(float(loss.iloc[-1]), 1e-9)
    return float(100.0 - (100.0 / (1.0 + rs)))


def _estimate_win_prob(close: pd.Series, rsi: float, st_dir: str, macd_hist: float, adx: float, regime_aligned: bool) -> float:
    """Calibrate directional hit-rate from recent 10-day forward trend persistence + indicator confluence."""
    fwd_5 = (close.shift(-5) / close - 1.0).dropna().tail(80)
    base_hit = float((fwd_5 > 0.002).mean()) if len(fwd_5) >= 20 else 0.50
    base_hit = float(np.clip(base_hit, 0.35, 0.68))

    adj = 0.0
    if st_dir == "BULL":
        adj += 0.06
    else:
        adj -= 0.06
    if macd_hist > 0:
        adj += 0.04
    if 42 <= rsi <= 66:
        adj += 0.04
    elif rsi > 74:
        adj -= 0.06
    if adx >= 22:
        adj += 0.03
    if regime_aligned:
        adj += 0.04
    return round(float(np.clip((base_hit + adj) * 100.0, 28.0, 82.0)), 1)


def generate_signals(
    prices_df: pd.DataFrame,
    ohlc_history: Dict[str, pd.DataFrame],
    quotes: Dict[str, Quote],
    regime: RegimeState,
    nav_inr: float,
    config: RiskConfig,
) -> List[Signal]:
    """Score every tradable Indian instrument and apply the 7-Gate High-Conviction Profitability Filter."""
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

        # Fast scalar indicator computation (avoids building 25 full chart-series dicts per tick)
        ohlc = ohlc_history.get(sym)
        if ohlc is not None and len(ohlc) >= 30:
            oc = ohlc["close"].astype(float)
            oh = ohlc["high"].astype(float)
            ol = ohlc["low"].astype(float)
            ov = ohlc["volume"].astype(float).clip(lower=1.0)
            prev_c = oc.shift(1)
            tr = pd.concat([oh - ol, (oh - prev_c).abs(), (ol - prev_c).abs()], axis=1).max(axis=1)
            atr_s = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()
            atr = float(atr_s.iloc[-1]) if float(atr_s.iloc[-1]) > 0 else ltp * 0.018

            # Lightweight MACD histogram
            m_fast = oc.ewm(span=12, adjust=False).mean()
            m_slow = oc.ewm(span=26, adjust=False).mean()
            m_line = m_fast - m_slow
            macd_hist = round(float((m_line - m_line.ewm(span=9, adjust=False).mean()).iloc[-1]), 2)

            # Lightweight ADX proxy (14-bar smoothed directional movement)
            up_m = oh.diff()
            dn_m = -ol.diff()
            p_dm = pd.Series(np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0), index=ohlc.index)
            m_dm = pd.Series(np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0), index=ohlc.index)
            atr_safe = atr_s.replace(0.0, np.nan)
            p_di = 100.0 * (p_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe)
            m_di = 100.0 * (m_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe)
            dx = 100.0 * ((p_di - m_di).abs() / (p_di + m_di).replace(0.0, np.nan))
            adx_14 = round(float(dx.ewm(alpha=1.0 / 14.0, adjust=False).mean().fillna(20.0).iloc[-1]), 1)

            # Supertrend proxy (price vs EMA21 + ATR band)
            st_band = float(oc.ewm(span=21, adjust=False).mean().iloc[-1])
            st_dir = "BULL" if ltp >= st_band * 0.995 and ema12 >= ema26 * 0.995 else "BEAR"

            # OBV trend & RVOL
            obv_10 = float((np.sign(oc.diff().fillna(0.0)) * ov).tail(10).sum())
            obv_trend = "ACCUMULATION" if obv_10 > 0 else "DISTRIBUTION"
            rvol = round(float(ov.iloc[-1] / max(float(ov.tail(20).mean()), 1.0)), 2)
        else:
            atr = ltp * 0.018
            st_dir = "BULL" if ema12 >= ema26 else "BEAR"
            adx_14 = 20.0
            macd_hist = 0.0
            obv_trend = "ACCUMULATION"
            rvol = 1.0

        ann_vol = float(close.pct_change().dropna().tail(60).std() * np.sqrt(252))

        # Sub-scores (0..100)
        momentum_score = float(np.clip(50.0 + (0.6 * ret_20 + 0.4 * ret_60) * 180.0, 5.0, 98.0))
        trend_spread = ((ema12 / max(ema26, 1e-9)) - 1.0) * 0.65 + ((ema26 / max(ema50, 1e-9)) - 1.0) * 0.35
        trend_score = float(np.clip(50.0 + trend_spread * 700.0 + (8.0 if st_dir == "BULL" else -8.0), 5.0, 98.0))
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

        if composite >= 70.0:
            action = "STRONG_BUY"
        elif composite >= 57.0:
            action = "BUY"
        elif composite >= 42.0:
            action = "HOLD"
        elif composite >= 30.0:
            action = "TRIM"
        else:
            action = "AVOID"

        horizon = "Positional" if spec.is_hedge or ann_vol < 0.18 else ("Swing" if ann_vol < 0.27 else "Intraday")
        stop_dist = max(atr * 1.5, ltp * 0.015)
        target_dist = stop_dist * (2.25 if action in ("STRONG_BUY", "BUY") else 1.7)
        stop_loss = round(max(0.05, ltp - stop_dist), 2)
        target = round(ltp + target_dist, 2)
        rr = round(target_dist / max(stop_dist, 1e-9), 2)

        # Volatility / risk-per-trade position sizing, capped by single-position limit
        risk_budget_inr = max(nav_inr * (config.default_risk_per_trade_pct / 100.0), 100.0)
        qty_by_risk = int(risk_budget_inr / max(stop_dist, 1e-6))
        max_notional = nav_inr * (config.max_single_position_pct / 100.0) * 0.90
        qty_by_cap = int(max_notional / max(ltp, 1e-6))
        suggested_qty = max(1, min(qty_by_risk, qty_by_cap)) if action in ("STRONG_BUY", "BUY") else 0

        # Estimate exact round-trip Indian statutory cost (BUY + SELL) & Net Expected Value (EV)
        eval_qty = max(suggested_qty, 1)
        buy_cost = calculate_indian_costs(spec.segment, Side.BUY, eval_qty, ltp, config.slippage_bps).total_charges
        sell_cost = calculate_indian_costs(spec.segment, Side.SELL, eval_qty, target, config.slippage_bps).total_charges
        rt_cost = round(buy_cost + sell_cost, 2)

        gross_reward = target_dist * eval_qty
        target_after_cost = round(gross_reward - rt_cost, 2)
        risk_inr = round(stop_dist * eval_qty + rt_cost, 2)

        regime_aligned = (
            (regime.label in ("LOW_VOL_BULL", "HIGH_VOL_BULL") and action in ("STRONG_BUY", "BUY") and not spec.is_hedge)
            or (regime.label == "RISK_OFF_BEAR" and (spec.is_hedge or spec.beta_prior < 0.85))
            or (regime.label == "SIDEWAYS_MEAN_REV" and 32 <= rsi <= 68)
        )

        win_prob = _estimate_win_prob(close, rsi, st_dir, macd_hist, adx_14, regime_aligned)
        p_win = win_prob / 100.0
        ev_inr = round((p_win * target_after_cost) - ((1.0 - p_win) * risk_inr), 2)

        # 7-Gate Institutional Profitability Filter (to suppress low-quality noisy trades!)
        filter_reasons: List[str] = []
        gates_passed = 0

        # Gate 1: Supertrend / EMA trend agreement
        if st_dir == "BULL" and ema12 >= ema26 * 0.995:
            gates_passed += 1
        else:
            filter_reasons.append(f"Trend/Supertrend bearish ({st_dir})")

        # Gate 2: Momentum confirmation (MACD / Trend score)
        if macd_hist >= 0 or trend_score >= 60:
            gates_passed += 1
        else:
            filter_reasons.append("MACD momentum negative")

        # Gate 3: Not overbought / safe entry zone
        if 34 <= rsi <= 70 and z_score <= 2.1:
            gates_passed += 1
        else:
            filter_reasons.append(f"Extended entry (RSI {rsi:.0f}, Z {z_score:+.1f})")

        # Gate 4: Participation / ADX or Volume support
        if adx_14 >= 18 or obv_trend == "ACCUMULATION" or rvol >= 1.05:
            gates_passed += 1
        else:
            filter_reasons.append(f"Weak participation (ADX {adx_14:.1f})")

        # Gate 5: Risk-Reward >= 2.0x
        if rr >= 2.0:
            gates_passed += 1
        else:
            filter_reasons.append(f"R:R below 2.0x ({rr:.2f}x)")

        # Gate 6: Market regime aligned
        if regime_aligned:
            gates_passed += 1
        else:
            filter_reasons.append(f"Not aligned with {regime.label}")

        # Gate 7: Cost-hurdle & Positive Expected Value (EV > 0 and reward > 5x Indian taxes/fees)
        cost_ratio_ok = gross_reward >= max(rt_cost * 4.5, 1.0)
        if ev_inr > 0 and cost_ratio_ok:
            gates_passed += 1
        else:
            filter_reasons.append(f"Low net EV (₹{ev_inr:+.0f} after ₹{rt_cost:.0f} fees)")

        if action in ("STRONG_BUY", "BUY") and gates_passed >= 6 and ev_inr > 0:
            conviction_tier = "A+_TRIGGER"
            whatsapp_trigger = True
        elif action in ("STRONG_BUY", "BUY") and gates_passed >= 5:
            conviction_tier = "A_WATCH"
            whatsapp_trigger = False
        elif action == "HOLD":
            conviction_tier = "B_HOLD"
            whatsapp_trigger = False
        else:
            conviction_tier = "FILTERED_OUT"
            whatsapp_trigger = False

        affordable_10k = ltp <= 2500.0  # Sensible single-share sizing for ₹10,000 starter account

        confidence = round(float(np.clip(50.0 + abs(composite - 50.0) * 0.8 + (gates_passed - 3) * 3.0, 35.0, 96.0)), 1)

        if conviction_tier == "A+_TRIGGER":
            rationale = f"A+ CONFLUENCE ({gates_passed}/7 gates): {st_dir} Supertrend, EV +₹{ev_inr:,.0f} after fees, Win% {win_prob:.0f}%."
        elif spec.is_hedge and action in ("STRONG_BUY", "BUY"):
            rationale = f"Defensive hedge bid ({regime.display_name}); low beta {spec.beta_prior:.2f} cushions tail risk."
        elif action in ("STRONG_BUY", "BUY"):
            rationale = f"Constructive setup ({gates_passed}/7 gates), RSI {rsi:.1f}, Z {z_score:+.2f}; watch: {', '.join(filter_reasons[:2]) or 'minor lag'}."
        elif action == "HOLD":
            rationale = f"Balanced factors ({gates_passed}/7 gates, RSI {rsi:.1f}); wait for cleaner breakout."
        else:
            rationale = f"Filtered out to protect capital: {'; '.join(filter_reasons[:2]) or 'weak momentum'}."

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
                conviction_tier=conviction_tier,
                gates_passed=gates_passed,
                gates_total=7,
                win_prob_pct=win_prob,
                expected_value_inr=ev_inr,
                estimated_cost_inr=rt_cost,
                target_after_cost_inr=target_after_cost,
                risk_inr=risk_inr,
                affordable_10k=affordable_10k,
                supertrend_dir=st_dir,
                adx_14=adx_14,
                macd_hist=macd_hist,
                whatsapp_trigger=whatsapp_trigger,
                filter_reasons=filter_reasons,
            )
        )

    # Sort A+ triggers first, then by gates passed & composite score
    tier_rank = {"A+_TRIGGER": 0, "A_WATCH": 1, "B_HOLD": 2, "FILTERED_OUT": 3}
    signals.sort(key=lambda s: (tier_rank.get(s.conviction_tier, 9), -s.gates_passed, -s.composite_score))
    return signals
