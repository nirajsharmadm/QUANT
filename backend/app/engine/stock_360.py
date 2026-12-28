"""Universal Stock 360° Analysis & Decision Brief Engine (₹0/month).

Works for any symbol in the 27-symbol NSE universe AND any arbitrary NSE ticker
fetched live via yfinance (<SYMBOL>.NS) with an in-memory 10-minute cache.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from app.adapters.dhan_client import dhan_scrip_master
from app.adapters.fundamentals import FundamentalsProvider
from app.adapters.indian_costs import calculate_indian_costs
from app.core.config import RiskConfig
from app.core.models import RegimeState, Segment, Side
from app.core.universe import UNIVERSE_BY_SYMBOL
from app.engine.indicators import compute_full_indicators
from app.engine.risk import STRESS_SCENARIOS

# Simple in-memory cache for ad-hoc symbols fetched outside the 27-symbol universe
_ADHOC_CACHE: Dict[str, Tuple[float, pd.DataFrame, Dict[str, Any]]] = {}
_CACHE_TTL_SEC = 600.0


def _fetch_adhoc_nse(symbol: str) -> Tuple[Optional[pd.DataFrame], Dict[str, Any], Optional[str]]:
    sym = symbol.strip().upper()
    cached = _ADHOC_CACHE.get(sym)
    if cached and (time.time() - cached[0]) < _CACHE_TTL_SEC:
        return cached[1], cached[2], None

    try:
        import yfinance as yf  # type: ignore[import-not-found]

        yf_ticker = f"{sym}.NS" if not sym.endswith((".NS", ".BO", "^NSEI", "^NSEBANK")) else sym
        t = yf.Ticker(yf_ticker)
        hist = t.history(period="1y", interval="1d", auto_adjust=True)
        if hist is None or hist.empty or len(hist) < 35:
            return None, {}, f"No sufficient NSE price history found for '{sym}' (tried {yf_ticker})."
        hist = hist.rename(columns={c: c.lower() for c in hist.columns})
        ohlc = hist[["open", "high", "low", "close", "volume"]].dropna()
        info = {}
        try:
            fi = t.info or {}
            info = {
                "name": fi.get("longName") or fi.get("shortName") or sym,
                "sector": fi.get("sector") or "Equity",
                "industry": fi.get("industry") or "",
                "market_cap_cr": round(float(fi.get("marketCap", 0) or 0) / 1e7, 0) if fi.get("marketCap") else None,
                "pe_ratio": round(float(fi["trailingPE"]), 2) if fi.get("trailingPE") else None,
                "roe_pct": round(float(fi["returnOnEquity"]) * 100.0, 2) if fi.get("returnOnEquity") else None,
                "beta": round(float(fi["beta"]), 2) if fi.get("beta") else 1.0,
            }
        except Exception:
            info = {"name": sym, "sector": "Equity", "beta": 1.0}
        _ADHOC_CACHE[sym] = (time.time(), ohlc, info)
        return ohlc, info, None
    except Exception as exc:
        return None, {}, f"Could not fetch live NSE data for '{sym}': {type(exc).__name__}"


def _build_event_sensitivity(sector: str, beta: float) -> List[Dict[str, Any]]:
    """Estimate how this stock's sector reacts to the major macro/geopolitical/tariff/political shocks."""
    focus_ids = [
        "tariff_war",
        "geopolitical_war",
        "political_instability",
        "us_recession",
        "rbi_hawkish",
        "crude_spike",
        "fii_outflow",
    ]
    out: List[Dict[str, Any]] = []
    for sc in STRESS_SCENARIOS:
        if sc["id"] not in focus_ids:
            continue
        mult = sc["sector_multipliers"].get(sector, beta)
        if sector == "Commodities":
            est_pct = float(sc["gold_shock_pct"])
        elif sector == "Fixed Income":
            est_pct = round(-sc["rate_shock_bps"] * 0.002, 2)
        else:
            est_pct = float(sc["nifty_shock_pct"]) * (0.55 * float(mult) + 0.45 * float(beta))
        est_pct = round(est_pct, 1)
        if est_pct >= 2.0:
            stance = "TAILWIND / HEDGE"
        elif est_pct <= -12.0:
            stance = "HIGH RISK"
        elif est_pct <= -6.0:
            stance = "MODERATE RISK"
        else:
            stance = "RESILIENT"
        out.append(
            {
                "id": sc["id"],
                "name": sc["name"],
                "category": sc["category"],
                "probability_tier": sc.get("probability_tier", "Medium"),
                "duration_est": sc.get("duration_est", "2–6 Weeks"),
                "est_impact_pct": est_pct,
                "stance": stance,
                "playbook": sc.get("playbook", ""),
            }
        )
    out.sort(key=lambda x: x["est_impact_pct"])
    return out


def build_stock_360_analysis(
    symbol: str,
    ohlc_history: Dict[str, pd.DataFrame],
    regime: RegimeState,
    config: RiskConfig,
    fundamentals_provider: FundamentalsProvider,
    in_universe: bool = True,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    if sym.endswith(".NS"):
        sym = sym[:-3]

    spec = UNIVERSE_BY_SYMBOL.get(sym)
    ohlc: Optional[pd.DataFrame] = ohlc_history.get(sym) if spec else None
    meta: Dict[str, Any] = {}
    data_source = "universe_live" if spec else "yfinance_adhoc"

    if spec:
        meta = {
            "name": spec.name,
            "sector": spec.sector,
            "segment": spec.segment.value,
            "beta": spec.beta_prior,
            "in_universe": True,
        }
    if ohlc is None or len(ohlc) < 35:
        adhoc_df, adhoc_info, err = _fetch_adhoc_nse(sym)
        if adhoc_df is None:
            return {"ok": False, "symbol": sym, "error": err or f"Symbol '{sym}' not found."}
        ohlc = adhoc_df
        data_source = "yfinance_adhoc"
        if not spec:
            meta = {
                "name": adhoc_info.get("name", sym),
                "sector": adhoc_info.get("sector", "Equity"),
                "segment": Segment.EQ_DELIVERY.value,
                "beta": float(adhoc_info.get("beta") or 1.0),
                "market_cap_cr": adhoc_info.get("market_cap_cr"),
                "pe_ratio": adhoc_info.get("pe_ratio"),
                "roe_pct": adhoc_info.get("roe_pct"),
                "in_universe": False,
            }

    close = ohlc["close"].astype(float)
    ltp = float(close.iloc[-1])
    prev_c = float(close.iloc[-2]) if len(close) >= 2 else ltp
    day_chg_pct = round(((ltp - prev_c) / max(prev_c, 1e-9)) * 100.0, 2)
    ret_5d = round(((ltp - float(close.iloc[-6])) / max(float(close.iloc[-6]), 1e-9)) * 100.0, 2) if len(close) >= 6 else 0.0
    ret_20d = round(((ltp - float(close.iloc[-21])) / max(float(close.iloc[-21]), 1e-9)) * 100.0, 2) if len(close) >= 21 else 0.0
    high_52w = float(ohlc["high"].astype(float).tail(252).max())
    low_52w = float(ohlc["low"].astype(float).tail(252).min())
    range_pos_pct = round(((ltp - low_52w) / max(high_52w - low_52w, 1e-9)) * 100.0, 1)

    ind = compute_full_indicators(ohlc, sym, tail=60)
    latest = ind["latest"]
    atr = float(latest.get("atr_14") or (ltp * 0.02))
    rsi = float(latest.get("rsi_14") or 50.0)
    adx = float(latest.get("adx_14") or 20.0)
    macd_hist = float(latest.get("macd_hist") or 0.0)
    st_dir = str(latest.get("supertrend_dir") or "BULL")
    ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1]) if len(close) >= 120 else ema50
    vol_s = ohlc["volume"].astype(float)
    rvol = round(float(vol_s.iloc[-1]) / max(float(vol_s.tail(20).mean()), 1.0), 2)

    # Trade plan & fee-aware sizing based on user's configured capital
    risk_dist = max(atr * 1.8, ltp * 0.02)
    stop_loss = round(max(0.05, ltp - risk_dist), 2)
    target_1 = round(ltp + risk_dist * 2.3, 2)
    target_2 = round(ltp + risk_dist * 3.5, 2)
    rr = round((target_1 - ltp) / max(ltp - stop_loss, 1e-9), 2)

    cap = max(float(config.initial_capital_inr), 1000.0)
    risk_budget = cap * 0.015  # 1.5% risk per trade
    max_pos_val = cap * (float(config.max_single_position_pct) / 100.0)
    qty_by_risk = int(risk_budget / max(risk_dist, 1e-9))
    qty_by_cap = int(max_pos_val / max(ltp, 1e-9))
    suggested_qty = max(1, min(qty_by_risk if qty_by_risk > 0 else 1, max(1, qty_by_cap)))
    est_capital_inr = round(suggested_qty * ltp, 2)

    seg = Segment(meta["segment"]) if meta.get("segment") in Segment._value2member_map_ else Segment.EQ_DELIVERY
    buy_fee = calculate_indian_costs(seg, Side.BUY, suggested_qty, ltp, config.slippage_bps, include_dp_charge=True)
    sell_fee = calculate_indian_costs(seg, Side.SELL, suggested_qty, target_1, config.slippage_bps, include_dp_charge=True)
    round_trip_fees = round(buy_fee.total_charges + sell_fee.total_charges, 2)
    gross_profit_t1 = (target_1 - ltp) * suggested_qty
    gross_loss_sl = (ltp - stop_loss) * suggested_qty
    net_profit_t1 = round(gross_profit_t1 - round_trip_fees, 2)
    net_loss_sl = round(gross_loss_sl + round_trip_fees, 2)

    # 7-Gate Decision Checklist
    gates = [
        {
            "name": "Trend & Supertrend",
            "passed": st_dir == "BULL" and ltp >= ema21 * 0.995,
            "detail": f"ST {st_dir} · LTP ₹{ltp:,.2f} vs EMA21 ₹{ema21:,.2f}",
        },
        {
            "name": "Momentum (MACD)",
            "passed": macd_hist > 0,
            "detail": f"MACD Hist {macd_hist:+.3f} ({'positive' if macd_hist > 0 else 'negative'})",
        },
        {
            "name": "RSI Healthy Zone",
            "passed": 42 <= rsi <= 72,
            "detail": f"RSI {rsi:.1f} (sweet spot: 42–72)",
        },
        {
            "name": "Trend Strength (ADX)",
            "passed": adx >= 20,
            "detail": f"ADX {adx:.1f} ({'trending' if adx >= 20 else 'weak / sideways'})",
        },
        {
            "name": "Volume (RVOL)",
            "passed": rvol >= 0.85,
            "detail": f"RVOL {rvol:.2f}x vs 20-day average",
        },
        {
            "name": "Risk : Reward ≥ 2.0x",
            "passed": rr >= 2.0 and net_profit_t1 > round_trip_fees * 2.5,
            "detail": f"R:R {rr:.2f}x · Net T1 ₹{net_profit_t1:,.0f} vs Fees ₹{round_trip_fees:,.0f}",
        },
        {
            "name": "Market Regime Fit",
            "passed": regime.india_vix < 20.0,
            "detail": f"India VIX {regime.india_vix:.2f} · {regime.display_name}",
        },
    ]
    gates_passed = sum(1 for g in gates if g["passed"])

    # Fundamentals & earnings safety
    fund = fundamentals_provider.get_fundamentals(sym, allow_network=bool(spec))
    earnings_safe = bool(fund.get("earnings_safe", True))
    earnings_days = fund.get("earnings_days_away")

    score = round(
        (gates_passed / 7.0) * 80.0
        + (10.0 if ltp > ema200 else 0.0)
        + (10.0 if earnings_safe else -10.0),
        1,
    )
    score = max(0.0, min(100.0, score))

    if gates_passed >= 6 and earnings_safe and regime.india_vix < 20:
        verdict = "STRONG_BUY"
        verdict_label = "STRONG BUY / A+ SETUP"
        best_horizon = "Swing (3–15 days)"
    elif gates_passed >= 5 and earnings_safe:
        verdict = "BUY"
        verdict_label = "BUY / FAVORABLE"
        best_horizon = "Swing (5–20 days)"
    elif gates_passed >= 3:
        verdict = "WAIT"
        verdict_label = "WAIT / WATCHLIST"
        best_horizon = "Wait for confirmation"
    else:
        verdict = "AVOID"
        verdict_label = "AVOID / HIGH RISK"
        best_horizon = "Stay in cash"

    # Plain-English pros & risks
    pros: List[str] = []
    risks: List[str] = []
    if st_dir == "BULL" and ltp > ema21:
        pros.append(f"Uptrend active: trading above EMA21 (₹{ema21:,.2f}) with bullish Supertrend.")
    else:
        risks.append(f"Trend caution: Supertrend is {st_dir} or price is below EMA21 (₹{ema21:,.2f}).")
    if ltp > ema200:
        pros.append(f"Long-term trend bullish (above EMA200 ₹{ema200:,.2f}).")
    else:
        risks.append(f"Trading below long-term EMA200 (₹{ema200:,.2f}) — overhead supply possible.")
    if macd_hist > 0:
        pros.append("Positive MACD momentum histogram supporting upside follow-through.")
    else:
        risks.append("Negative MACD momentum — sellers still control short-term swings.")
    if adx >= 25:
        pros.append(f"Strong directional trend (ADX {adx:.1f}).")
    elif adx < 18:
        risks.append(f"Weak/choppy trend (ADX {adx:.1f}) — higher chance of stop-loss whipsaw.")
    if rsi > 72:
        risks.append(f"Overbought (RSI {rsi:.1f}) — avoid chasing; wait for a pullback.")
    elif rsi < 38:
        risks.append(f"Oversold/weak momentum (RSI {rsi:.1f}) — confirm reversal before buying.")
    if not earnings_safe:
        risks.append(f"Earnings event caution: results in ~{earnings_days} day(s) — high gap risk.")
    if net_profit_t1 <= round_trip_fees * 3:
        risks.append(f"Indian fees (₹{round_trip_fees:.0f} incl. DP charge) are high vs target — consider larger swing move.")
    if regime.india_vix >= 20:
        risks.append(f"Elevated India VIX ({regime.india_vix:.1f}) — reduce position size by half.")
    if not pros:
        pros.append("Defined stop-loss & fee-aware sizing keep downside capped.")

    dhan_info = dhan_scrip_master.lookup(sym)

    return {
        "ok": True,
        "symbol": sym,
        "name": meta.get("name", sym),
        "sector": meta.get("sector", "Equity"),
        "segment": seg.value,
        "in_universe": bool(spec),
        "data_source": data_source,
        "dhan": dhan_info,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "decision_score": score,
        "best_horizon": best_horizon,
        "price": {
            "ltp": round(ltp, 2),
            "day_chg_pct": day_chg_pct,
            "ret_5d_pct": ret_5d,
            "ret_20d_pct": ret_20d,
            "high_52w": round(high_52w, 2),
            "low_52w": round(low_52w, 2),
            "range_pos_pct": range_pos_pct,
            "dist_from_52w_high_pct": round(((ltp - high_52w) / max(high_52w, 1e-9)) * 100.0, 1),
        },
        "trade_plan": {
            "entry": round(ltp, 2),
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "risk_reward": rr,
            "suggested_qty": suggested_qty,
            "est_capital_inr": est_capital_inr,
            "round_trip_fees_inr": round_trip_fees,
            "net_profit_t1_inr": net_profit_t1,
            "net_loss_sl_inr": net_loss_sl,
            "account_capital_inr": round(cap, 2),
        },
        "indicators": {
            "ema_21": round(ema21, 2),
            "ema_50": round(ema50, 2),
            "ema_200": round(ema200, 2),
            "rsi_14": round(rsi, 1),
            "adx_14": round(adx, 1),
            "macd_hist": round(macd_hist, 3),
            "supertrend_dir": st_dir,
            "atr_14": round(atr, 2),
            "rvol": rvol,
            "pivot": latest.get("pivot"),
            "support_1": latest.get("s1"),
            "resistance_1": latest.get("r1"),
        },
        "gates_passed": gates_passed,
        "gates_total": 7,
        "gates": gates,
        "fundamentals": {
            "pe_ratio": fund.get("pe_ratio") or meta.get("pe_ratio"),
            "roe_pct": fund.get("roe_pct") or meta.get("roe_pct"),
            "market_cap_cr": meta.get("market_cap_cr"),
            "earnings_days_away": earnings_days,
            "earnings_safe": earnings_safe,
            "beta": round(float(meta.get("beta") or 1.0), 2),
        },
        "events": _build_event_sensitivity(meta.get("sector", "Equity"), float(meta.get("beta") or 1.0)),
        "pros": pros,
        "risks": risks,
    }
