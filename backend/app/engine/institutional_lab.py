"""Institutional 6-Firm Portfolio Grading, Future Financial Crisis Prediction,
and Live Recent Macro Events Probability Integration Engine (₹0/month).

Grades the user's live portfolio through the analytical lenses of:
1. BlackRock (Aladdin Risk & Factor Control)
2. Vanguard Group (Low-Cost Core, Diversification & Fee Efficiency)
3. Fidelity Investments (Quality, Fundamentals & Earnings Safety)
4. Goldman Sachs Group (Tactical Alpha, Momentum & Risk-Reward Asymmetry)
5. JPMorgan Chase (Macro Liquidity Shield & Rate/Credit Resilience)
6. State Street Investment Management (SPDR Regime, Sector Balance & Hedge)
"""

from __future__ import annotations

import math
import time
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
import pandas as pd

from app.core.config import RiskConfig
from app.core.models import Position, RegimeState, RiskSnapshot
from app.engine.risk import STRESS_SCENARIOS

_NEWS_CACHE: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
_NEWS_TTL_SEC = 600.0

_EVENT_KEYWORDS: Dict[str, List[str]] = {
    "tariff_war": ["tariff", "trade war", "customs duty", "import duty", "export ban", "sanctions", "trump tariff"],
    "geopolitical_war": ["war", "missile", "strike", "middle east", "iran", "israel", "russia", "ukraine", "border", "conflict", "red sea", "china taiwan"],
    "political_instability": ["election", "coalition", "parliament", "budget", "policy shock", "political", "shutdown", "cabinet"],
    "us_recession": ["recession", "unemployment", "fed cut", "hard landing", "nasdaq crash", "wall street selloff", "us gdp"],
    "china_deflation": ["china slowdown", "china deflation", "evergrande", "steel dumping", "commodity crash", "iron ore"],
    "nbfc_credit_freeze": ["nbfc", "default", "liquidity crunch", "credit crisis", "bank run", "bond yield spike", "npas"],
    "rbi_hawkish": ["rbi", "repo rate", "inflation", "hawkish", "rate hike", "mpc", "cpi"],
    "fii_outflow": ["fii", "rupee", "inr", "dollar", "dxy", "foreign selling", "outflow"],
    "crude_spike": ["crude", "brent", "opec", "oil price", "oil spike", "energy crisis"],
}

_BASE_PROBS: Dict[str, float] = {
    "tariff_war": 28.0,
    "geopolitical_war": 24.0,
    "political_instability": 14.0,
    "us_recession": 18.0,
    "china_deflation": 16.0,
    "nbfc_credit_freeze": 8.0,
    "covid_2020": 4.0,
    "gfc_2008": 3.0,
    "rbi_hawkish": 20.0,
    "fii_outflow": 26.0,
    "crude_spike": 18.0,
    "election_vol": 12.0,
}


def _score_to_grade(score: float) -> str:
    if score >= 90:
        return "A+"
    if score >= 82:
        return "A"
    if score >= 74:
        return "B+"
    if score >= 65:
        return "B"
    if score >= 52:
        return "C"
    return "D"


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, val)), 1)


def _fetch_recent_macro_events() -> List[Dict[str, Any]]:
    """Fetch free live India & global macro/geopolitical headlines via Google News RSS."""
    global _NEWS_CACHE
    now = time.time()
    if _NEWS_CACHE[1] and (now - _NEWS_CACHE[0]) < _NEWS_TTL_SEC:
        return _NEWS_CACHE[1]

    url = "https://news.google.com/rss/search?q=India+stock+market+tariffs+OR+RBI+OR+geopolitics+OR+crude+OR+FII+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
    items: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                root = ET.fromstring(resp.text)
                for node in root.findall(".//item")[:20]:
                    title = (node.findtext("title") or "").strip()
                    pub = (node.findtext("pubDate") or "").strip()
                    link = (node.findtext("link") or "").strip()
                    if not title:
                        continue
                    title_l = title.lower()
                    matched: List[str] = []
                    for sc_id, kws in _EVENT_KEYWORDS.items():
                        if any(k in title_l for k in kws):
                            matched.append(sc_id)
                    items.append({
                        "title": title,
                        "published": pub[:16],
                        "link": link,
                        "matched_scenarios": matched,
                    })
    except Exception:
        pass

    if items:
        _NEWS_CACHE = (now, items)
    return items


def _compute_crisis_radar(
    prices_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    regime: RegimeState,
    risk: RiskSnapshot,
) -> Dict[str, Any]:
    """Compute data-driven Future Financial Crisis Probability Radar from live market telemetry."""
    vix = float(regime.india_vix)
    vix_score = _clamp(((vix - 11.0) / 22.0) * 100.0)

    # 1. Realized Volatility expansion (20d vs 120d)
    vol_ratio = 1.0
    if "NIFTY50" in returns_df.columns and len(returns_df) >= 60:
        ns = returns_df["NIFTY50"].dropna()
        v20 = float(ns.tail(20).std() * math.sqrt(252.0))
        v120 = float(ns.tail(min(120, len(ns))).std() * math.sqrt(252.0))
        vol_ratio = v20 / max(v120, 1e-6)
    vol_score = _clamp(((vol_ratio - 0.85) / 1.15) * 100.0)

    # 2. Cross-Asset Correlation spike (systemic stress proxy)
    avg_corr = 0.32
    cols = [c for c in ["NIFTY50", "RELIANCE", "HDFCBANK", "ICICIBANK", "TCS", "LT"] if c in returns_df.columns]
    if len(cols) >= 3 and len(returns_df) >= 30:
        cm = returns_df[cols].tail(30).corr().values
        upper = cm[np.triu_indices(len(cols), k=1)]
        upper = upper[np.isfinite(upper)]
        if len(upper) > 0:
            avg_corr = float(np.mean(upper))
    corr_score = _clamp(((avg_corr - 0.25) / 0.55) * 100.0)

    # 3. Breadth deterioration
    breadth = float(regime.market_breadth_pct)
    breadth_score = _clamp(((65.0 - breadth) / 55.0) * 100.0)

    # 4. Nifty drawdown from 52W/sample high
    dd_pct = 0.0
    if "NIFTY50" in prices_df.columns and len(prices_df) >= 20:
        np_s = prices_df["NIFTY50"].dropna()
        peak = float(np_s.max())
        cur = float(np_s.iloc[-1])
        dd_pct = abs(((cur - peak) / max(peak, 1e-6)) * 100.0)
    dd_score = _clamp((dd_pct / 20.0) * 100.0)

    composite = _clamp(
        0.30 * vix_score
        + 0.20 * vol_score
        + 0.18 * corr_score
        + 0.18 * breadth_score
        + 0.14 * dd_score
    )

    if composite >= 70:
        alert_level = "HIGH ALERT"
    elif composite >= 48:
        alert_level = "ELEVATED"
    elif composite >= 28:
        alert_level = "WATCH"
    else:
        alert_level = "CALM"

    # Model-estimated probabilities of a >= 10% correction (transparent statistical proxy)
    p_30d = round(min(85.0, max(3.0, composite * 0.42)), 1)
    p_90d = round(min(92.0, max(7.0, composite * 0.68 + 4.0)), 1)
    p_12m = round(min(96.0, max(14.0, composite * 0.85 + 12.0)), 1)

    indicators = [
        {
            "name": "India VIX Fear Gauge",
            "reading": f"{vix:.2f}",
            "threshold": "> 20.0 warning · > 28.0 crisis",
            "score": vix_score,
            "status": "RED" if vix >= 25 else "AMBER" if vix >= 17 else "GREEN",
        },
        {
            "name": "Volatility Expansion (20d/120d)",
            "reading": f"{vol_ratio:.2f}x",
            "threshold": "> 1.35x warning · > 1.75x spike",
            "score": vol_score,
            "status": "RED" if vol_ratio >= 1.65 else "AMBER" if vol_ratio >= 1.25 else "GREEN",
        },
        {
            "name": "Cross-Asset Correlation",
            "reading": f"{avg_corr:.2f}",
            "threshold": "> 0.55 systemic · > 0.70 panic",
            "score": corr_score,
            "status": "RED" if avg_corr >= 0.68 else "AMBER" if avg_corr >= 0.50 else "GREEN",
        },
        {
            "name": "NSE Market Breadth",
            "reading": f"{breadth:.0f}%",
            "threshold": "< 40% weak · < 25% capitulation",
            "score": breadth_score,
            "status": "RED" if breadth < 28 else "AMBER" if breadth < 48 else "GREEN",
        },
        {
            "name": "NIFTY Drawdown from Peak",
            "reading": f"-{dd_pct:.1f}%",
            "threshold": "> 8% correction · > 15% stress",
            "score": dd_score,
            "status": "RED" if dd_pct >= 14 else "AMBER" if dd_pct >= 7 else "GREEN",
        },
    ]

    return {
        "composite_score": composite,
        "alert_level": alert_level,
        "prob_10pct_dd_30d": p_30d,
        "prob_10pct_dd_90d": p_90d,
        "prob_10pct_dd_12m": p_12m,
        "methodology_note": "Data-driven early-warning model combining India VIX, vol expansion, correlation spike, breadth, and peak drawdown. Estimates are probabilistic risk guides, not certainties.",
        "indicators": indicators,
    }


def build_institutional_lab(
    positions: List[Position],
    risk: RiskSnapshot,
    regime: RegimeState,
    config: RiskConfig,
    prices_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    stress_results: List[Any],
    dhan_holdings: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build complete 6-firm portfolio grading, crisis prediction radar, and event probability summary."""
    nav = max(float(risk.nav_inr), 1.0)
    max_sec = max(risk.sector_exposures.values(), default=0.0)
    max_pos = max((p.weight_pct for p in positions), default=0.0)
    defensive_wt = sum(
        p.weight_pct for p in positions if p.sector in ("Fixed Income", "Commodities")
    ) + ((risk.cash_inr / nav) * 100.0)
    core_etf_wt = sum(
        p.weight_pct for p in positions if p.symbol in ("NIFTYBEES", "BANKBEES", "GOLDBEES", "LIQUIDBEES", "ITBEES", "SILVERBEES")
    )
    gold_wt = sum(p.weight_pct for p in positions if p.symbol == "GOLDBEES" or p.sector == "Commodities")
    fin_wt = float(risk.sector_exposures.get("Financials", 0.0))
    n_holdings = len(positions)
    breach_count = sum(1 for s in stress_results if getattr(s, "survival_status", "") == "BREACH")

    # 1. BlackRock (Aladdin Risk Lens)
    br_score = _clamp(
        95.0
        - max(0.0, risk.var_99_1d_pct - 1.5) * 18.0
        - max(0.0, max_sec - 28.0) * 1.4
        - max(0.0, max_pos - 18.0) * 1.5
        - breach_count * 7.5
        + (risk.diversification_ratio - 1.0) * 10.0
    )

    # 2. Vanguard Group (Low-Cost Core & Diversification Lens)
    vg_score = _clamp(
        52.0
        + min(26.0, core_etf_wt * 0.65)
        + min(16.0, n_holdings * 2.2)
        - max(0.0, max_pos - 22.0) * 1.2
        + (6.0 if config.slippage_bps <= 8 else 0.0)
    )

    # 3. Fidelity Investments (Quality, Balance & Fundamental Discipline)
    defensive_equity = sum(p.weight_pct for p in positions if p.sector in ("Healthcare", "FMCG", "IT"))
    fd_score = _clamp(
        60.0
        + min(18.0, defensive_equity * 0.55)
        + (14.0 if risk.portfolio_vol_ann_pct <= 16.0 else max(0.0, 14.0 - (risk.portfolio_vol_ann_pct - 16.0) * 1.5))
        - max(0.0, max_sec - 35.0) * 1.2
    )

    # 4. Goldman Sachs Group (Tactical Alpha, Sharpe & Asymmetry)
    gs_score = _clamp(
        58.0
        + risk.sharpe_ratio * 18.0
        + risk.sortino_ratio * 8.0
        + (8.0 if risk.total_pnl_pct > 0 else -6.0)
        - max(0.0, risk.max_drawdown_pct - 5.0) * 2.0
    )

    # 5. JPMorgan Chase (Macro Liquidity Shield & Rate/Credit Resilience)
    jpm_score = _clamp(
        55.0
        + min(26.0, defensive_wt * 0.85)
        + (12.0 if fin_wt <= 25.0 else max(-10.0, 12.0 - (fin_wt - 25.0) * 1.2))
        + (8.0 if risk.portfolio_beta <= 0.95 else max(-8.0, 8.0 - (risk.portfolio_beta - 0.95) * 20.0))
    )

    # 6. State Street (SPDR Regime, Sector Balance & Crisis Hedge)
    ss_score = _clamp(
        54.0
        + min(22.0, gold_wt * 1.8)
        + (16.0 if risk.diversification_ratio >= 1.4 else risk.diversification_ratio * 10.0)
        - max(0.0, max_sec - 30.0) * 1.1
        + (8.0 if not risk.circuit_breaker_triggered else -12.0)
    )

    firm_cards = [
        {
            "rank": 1,
            "firm": "BlackRock",
            "lens": "Aladdin Risk & Factor Control",
            "score": br_score,
            "grade": _score_to_grade(br_score),
            "key_metric": f"VaR(99%) {risk.var_99_1d_pct:.2f}% · {breach_count} breaches",
            "strength": f"Diversification ratio {risk.diversification_ratio:.2f}x with factor tracking.",
            "action": "Trim any single sector above 30% or add defensive hedge if stress breaches ≥ 2." if (breach_count >= 2 or max_sec > 30) else "Tail risk and factor limits are within Aladdin guardrails.",
        },
        {
            "rank": 2,
            "firm": "Vanguard Group",
            "lens": "Low-Cost Core & ETF Efficiency",
            "score": vg_score,
            "grade": _score_to_grade(vg_score),
            "key_metric": f"Core ETFs {core_etf_wt:.1f}% · {n_holdings} holdings",
            "strength": "Low-fee ETF core lowers Indian DP/STT drag over time.",
            "action": "Lift core ETF weight (NIFTYBEES / GOLDBEES / LIQUIDBEES) toward 30–40%." if core_etf_wt < 25 else "Strong low-cost core allocation anchoring long-term compounding.",
        },
        {
            "rank": 3,
            "firm": "Fidelity Investments",
            "lens": "Quality & Sector Balance",
            "score": fd_score,
            "grade": _score_to_grade(fd_score),
            "key_metric": f"Vol {risk.portfolio_vol_ann_pct:.1f}% · Defensive {defensive_equity:.1f}%",
            "strength": "Balances cyclical growth with earnings-resilient sectors.",
            "action": "Add Healthcare/FMCG/IT quality compounders to smooth earnings drawdowns." if defensive_equity < 15 else "Balanced quality mix across defensive & growth sectors.",
        },
        {
            "rank": 4,
            "firm": "Goldman Sachs Group",
            "lens": "Tactical Alpha & Sharpe Asymmetry",
            "score": gs_score,
            "grade": _score_to_grade(gs_score),
            "key_metric": f"Sharpe {risk.sharpe_ratio:.2f} · Max DD -{risk.max_drawdown_pct:.1f}%",
            "strength": f"Total P&L {risk.total_pnl_pct:+.2f}% with Sortino {risk.sortino_ratio:.2f}.",
            "action": "Focus only on 6/7–7/7 A+ setups with R:R ≥ 2.0x to improve Sharpe above 1.0." if risk.sharpe_ratio < 0.8 else "Healthy risk-adjusted alpha generation.",
        },
        {
            "rank": 5,
            "firm": "JPMorgan Chase",
            "lens": "Macro Liquidity & Rate Shield",
            "score": jpm_score,
            "grade": _score_to_grade(jpm_score),
            "key_metric": f"Liquidity Buffer {defensive_wt:.1f}% · β {risk.portfolio_beta:.2f}",
            "strength": f"Financials exposure at {fin_wt:.1f}% (credit cap 35%).",
            "action": "Hold at least 20–25% across Cash + LIQUIDBEES + GOLDBEES for rate/FII shocks." if defensive_wt < 20 else "Strong liquidity cushion for macro surprises.",
        },
        {
            "rank": 6,
            "firm": "State Street",
            "lens": "SPDR Regime & Crisis Hedge",
            "score": ss_score,
            "grade": _score_to_grade(ss_score),
            "key_metric": f"Gold Hedge {gold_wt:.1f}% · Max Sector {max_sec:.1f}%",
            "strength": "Systematic crisis-hedge overlay reduces crash drawdowns.",
            "action": "Keep 8–12% in GOLDBEES as an un-correlated war/tariff/INR hedge." if gold_wt < 7 else "Well-hedged against INR depreciation & geopolitical spikes.",
        },
    ]

    overall_score = round(sum(c["score"] for c in firm_cards) / len(firm_cards), 1)
    overall_grade = _score_to_grade(overall_score)

    # Top concrete upgrades
    upgrades: List[str] = []
    if risk.sharpe_ratio < 0.8:
        upgrades.append("Cut losing/sideways laggards and only stage A+ (6/7–7/7) setups with R:R ≥ 2.0x to lift Sharpe > 1.0.")
    if defensive_wt < 22:
        upgrades.append("Increase Cash + LIQUIDBEES + GOLDBEES cushion to ≥ 22% to absorb tariff/war volatility.")
    if breach_count >= 2:
        upgrades.append(f"{breach_count} stress scenarios show BREACH (-15%+). Trim highest-beta Financials/Cyclicals by 10–15%.")
    if gold_wt < 8:
        upgrades.append("Add GOLDBEES toward 8–12% as your primary INR/geopolitical crisis hedge.")
    if not upgrades:
        upgrades.append("Institutional balance looks solid — stay disciplined on hard stop-losses and avoid overtrading.")

    # Crisis Radar + Live Recent Events Probability Integration
    crisis_radar = _compute_crisis_radar(prices_df, returns_df, regime, risk)
    headlines = _fetch_recent_macro_events()

    event_hits: Dict[str, List[str]] = {}
    for h in headlines:
        for sc_id in h.get("matched_scenarios", []):
            event_hits.setdefault(sc_id, []).append(h["title"])

    prob_table: List[Dict[str, Any]] = []
    expected_weighted_shock_pct = 0.0
    total_w = 0.0
    for sr in stress_results:
        base_p = _BASE_PROBS.get(sr.id, 10.0)
        hits = event_hits.get(sr.id, [])
        # Each matched recent macro headline nudges scenario probability modestly (capped cleanly)
        live_p = min(65.0, round(base_p + len(hits) * 6.5 + (crisis_radar["composite_score"] * 0.12), 1))
        w = live_p / 100.0
        expected_weighted_shock_pct += w * float(sr.portfolio_impact_pct)
        total_w += w
        prob_table.append({
            "id": sr.id,
            "name": sr.name,
            "category": sr.category,
            "base_prob_pct": base_p,
            "live_prob_pct": live_p,
            "headline_count": len(hits),
            "sample_headlines": hits[:2],
            "portfolio_impact_pct": sr.portfolio_impact_pct,
            "portfolio_impact_inr": sr.portfolio_impact_inr,
            "survival_status": sr.survival_status,
        })
    prob_table.sort(key=lambda x: -x["live_prob_pct"])
    weighted_shock = round(expected_weighted_shock_pct / max(total_w, 1.0), 2)

    return {
        "overall_score": overall_score,
        "overall_grade": overall_grade,
        "firms": firm_cards,
        "top_upgrades": upgrades[:4],
        "crisis_radar": crisis_radar,
        "recent_events": headlines[:10],
        "news_source": "google_news_rss_live" if headlines else "baseline_priors_offline",
        "probability_adjusted_scenarios": prob_table,
        "expected_weighted_shock_pct": weighted_shock,
        "dhan_holdings_count": len(dhan_holdings or []),
    }
