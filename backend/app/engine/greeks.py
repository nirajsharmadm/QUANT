"""Black-Scholes-Merton pricing, Greeks, implied volatility, and Indian F&O payoff engine."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Literal
from scipy.stats import norm


def bs_price_and_greeks(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    iv: float,
    option_type: Literal["CE", "PE"] = "CE",
) -> Dict[str, float]:
    """Compute option price and full Greeks (Delta, Gamma, Theta/day, Vega/1%, Rho/1%)."""
    s = max(float(spot), 1e-6)
    k = max(float(strike), 1e-6)
    t = max(float(time_to_expiry_years), 1e-5)
    r = float(risk_free_rate)
    sigma = max(float(iv), 1e-4)

    sqrt_t = math.sqrt(t)
    d1 = (math.log(s / k) + (r + 0.5 * sigma * sigma) * t) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t

    nd1 = norm.cdf(d1)
    nd2 = norm.cdf(d2)
    npd1 = norm.pdf(d1)
    disc = math.exp(-r * t)

    if option_type == "CE":
        price = s * nd1 - k * disc * nd2
        delta = nd1
        theta_year = (-(s * npd1 * sigma) / (2 * sqrt_t)) - r * k * disc * nd2
        rho = (k * t * disc * nd2) / 100.0
    else:
        price = k * disc * norm.cdf(-d2) - s * norm.cdf(-d1)
        delta = nd1 - 1.0
        theta_year = (-(s * npd1 * sigma) / (2 * sqrt_t)) + r * k * disc * norm.cdf(-d2)
        rho = (-k * t * disc * norm.cdf(-d2)) / 100.0

    gamma = npd1 / (s * sigma * sqrt_t)
    vega = (s * npd1 * sqrt_t) / 100.0  # per 1% IV move
    theta_day = theta_year / 365.0

    return {
        "price": round(float(price), 2),
        "delta": round(float(delta), 4),
        "gamma": round(float(gamma), 6),
        "theta": round(float(theta_day), 2),
        "vega": round(float(vega), 2),
        "rho": round(float(rho), 2),
    }


def implied_volatility(
    market_price: float,
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    option_type: Literal["CE", "PE"] = "CE",
) -> float:
    """Solve implied volatility using bounded bisection (robust across deep ITM/OTM)."""
    low, high = 0.01, 2.50
    for _ in range(60):
        mid = 0.5 * (low + high)
        price = bs_price_and_greeks(spot, strike, time_to_expiry_years, risk_free_rate, mid, option_type)["price"]
        if abs(price - market_price) < 0.01:
            return round(mid, 4)
        if price < market_price:
            low = mid
        else:
            high = mid
    return round(0.5 * (low + high), 4)


def build_option_chain_snapshot(
    symbol: str,
    spot: float,
    vix_pct: float = 13.8,
    days_to_expiry: int = 7,
    risk_free_rate: float = 0.0675,
    lot_size: int = 75,
) -> Dict[str, Any]:
    """Generate a volatility-skewed NSE index or equity option chain snapshot with Greeks."""
    sym_u = symbol.upper()
    if sym_u == "BANKNIFTY":
        step = 100.0
    elif sym_u == "NIFTY50":
        step = 50.0
    elif spot >= 5000:
        step = 100.0
    elif spot >= 2000:
        step = 50.0
    elif spot >= 500:
        step = 10.0
    elif spot >= 150:
        step = 5.0
    else:
        step = 2.0
    atm = round(spot / step) * step
    t = max(days_to_expiry, 1) / 365.0
    base_iv = max(vix_pct, 8.0) / 100.0

    rows: List[Dict[str, Any]] = []
    for offset in range(-6, 7):
        strike = atm + offset * step
        moneyness = (strike - spot) / spot
        # Realistic Indian equity index skew: puts carry higher IV than calls
        skew = -0.35 * moneyness + 1.8 * (moneyness ** 2)
        iv_ce = max(0.08, base_iv + skew * 0.90)
        iv_pe = max(0.08, base_iv + skew * 1.15)
        ce = bs_price_and_greeks(spot, strike, t, risk_free_rate, iv_ce, "CE")
        pe = bs_price_and_greeks(spot, strike, t, risk_free_rate, iv_pe, "PE")

        # Synthetic OI profile peaked around ATM +/- 2-4 strikes (round-number magnets)
        oi_ce = int(1_400_000 * math.exp(-0.5 * ((offset - 2.2) / 2.6) ** 2) + 180_000)
        oi_pe = int(1_550_000 * math.exp(-0.5 * ((offset + 2.0) / 2.6) ** 2) + 190_000)
        rows.append(
            {
                "strike": strike,
                "is_atm": strike == atm,
                "ce_iv_pct": round(iv_ce * 100, 2),
                "ce_oi": oi_ce,
                **{f"ce_{k}": v for k, v in ce.items()},
                "pe_iv_pct": round(iv_pe * 100, 2),
                "pe_oi": oi_pe,
                **{f"pe_{k}": v for k, v in pe.items()},
            }
        )

    total_ce_oi = sum(r["ce_oi"] for r in rows)
    total_pe_oi = sum(r["pe_oi"] for r in rows)
    pcr = round(total_pe_oi / max(total_ce_oi, 1), 2)

    # Max Pain: expiry strike minimizing total intrinsic payout to option buyers
    max_pain_strike = atm
    min_payout = float("inf")
    for candidate in rows:
        k = float(candidate["strike"])
        payout = sum(
            max(0.0, k - float(r["strike"])) * int(r["ce_oi"])
            + max(0.0, float(r["strike"]) - k) * int(r["pe_oi"])
            for r in rows
        )
        if payout < min_payout:
            min_payout = payout
            max_pain_strike = int(k)

    skew_series = [
        {
            "strike": r["strike"],
            "ce_iv_pct": r["ce_iv_pct"],
            "pe_iv_pct": r["pe_iv_pct"],
            "iv_skew_pct": round(r["pe_iv_pct"] - r["ce_iv_pct"], 2),
            "ce_oi_lakhs": round(r["ce_oi"] / 1e5, 2),
            "pe_oi_lakhs": round(r["pe_oi"] / 1e5, 2),
        }
        for r in rows
    ]

    return {
        "symbol": symbol.upper(),
        "spot": round(spot, 2),
        "atm_strike": atm,
        "max_pain_strike": max_pain_strike,
        "lot_size": lot_size,
        "days_to_expiry": days_to_expiry,
        "base_iv_pct": round(base_iv * 100, 2),
        "pcr_oi": pcr,
        "skew_series": skew_series,
        "chain": rows,
    }


def compute_strategy_payoff(
    spot: float,
    legs: List[Dict[str, Any]],
    lot_size: int = 75,
    range_pct: float = 0.08,
    points: int = 49,
) -> Dict[str, Any]:
    """Compute expiry payoff curve, breakevens, max profit/loss, and net Greeks for multi-leg F&O strategies."""
    min_s = spot * (1.0 - range_pct)
    max_s = spot * (1.0 + range_pct)
    step = (max_s - min_s) / (points - 1)

    curve = []
    net_delta = net_gamma = net_theta = net_vega = 0.0
    for leg in legs:
        opt_type: Literal["CE", "PE"] = leg.get("option_type", "CE")
        qty_sign = 1 if leg.get("side", "BUY").upper() == "BUY" else -1
        lots = int(leg.get("lots", 1))
        strike = float(leg["strike"])
        dte = max(int(leg.get("days_to_expiry", 7)), 1)
        iv = float(leg.get("iv_pct", 14.0)) / 100.0
        g = bs_price_and_greeks(spot, strike, dte / 365.0, 0.0675, iv, opt_type)
        mult = qty_sign * lots * lot_size
        net_delta += g["delta"] * mult
        net_gamma += g["gamma"] * mult
        net_theta += g["theta"] * mult
        net_vega += g["vega"] * mult

    for i in range(points):
        s_exp = min_s + i * step
        pnl = 0.0
        for leg in legs:
            opt_type = leg.get("option_type", "CE")
            qty_sign = 1 if leg.get("side", "BUY").upper() == "BUY" else -1
            lots = int(leg.get("lots", 1))
            strike = float(leg["strike"])
            premium = float(leg["premium"])
            intrinsic = max(s_exp - strike, 0.0) if opt_type == "CE" else max(strike - s_exp, 0.0)
            pnl += qty_sign * (intrinsic - premium) * lots * lot_size
        curve.append({"underlying": round(s_exp, 1), "pnl_inr": round(pnl, 2)})

    pnls = [p["pnl_inr"] for p in curve]
    breakevens = []
    for i in range(len(curve) - 1):
        y1, y2 = curve[i]["pnl_inr"], curve[i + 1]["pnl_inr"]
        if (y1 <= 0 < y2) or (y1 >= 0 > y2):
            frac = abs(y1) / max(abs(y1) + abs(y2), 1e-9)
            be = curve[i]["underlying"] + frac * (curve[i + 1]["underlying"] - curve[i]["underlying"])
            breakevens.append(round(be, 1))

    return {
        "spot": round(spot, 2),
        "lot_size": lot_size,
        "max_profit_inr": round(max(pnls), 2),
        "max_loss_inr": round(min(pnls), 2),
        "breakevens": breakevens,
        "net_greeks": {
            "delta": round(net_delta, 2),
            "gamma": round(net_gamma, 4),
            "theta_per_day": round(net_theta, 2),
            "vega_per_1pct": round(net_vega, 2),
        },
        "curve": curve,
    }
