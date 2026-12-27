"""Aladdin-style institutional risk analytics, factor exposures, stress testing & pre-trade risk gate."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd
from scipy.stats import norm

from app.core.config import RiskConfig
from app.core.models import (
    Position,
    RiskCheckItem,
    RiskSnapshot,
    Side,
    StressScenarioResult,
)
from app.core.universe import UNIVERSE_BY_SYMBOL


STRESS_SCENARIOS = [
    {
        "id": "covid_2020",
        "name": "2020 COVID Liquidity Shock",
        "category": "Historical",
        "description": "Sharp global liquidity freeze replay (Nifty -28%, India VIX +32 pts, flight to Gold/Cash).",
        "nifty_shock_pct": -28.0,
        "vix_shock_pts": 32.0,
        "rate_shock_bps": -40.0,
        "gold_shock_pct": 8.0,
        "sector_multipliers": {"Financials": 1.25, "Auto": 1.30, "IT": 0.72, "FMCG": 0.55, "Healthcare": 0.65, "Commodities": -0.28, "Fixed Income": -0.02},
    },
    {
        "id": "gfc_2008",
        "name": "2008 Global Financial Crisis",
        "category": "Historical",
        "description": "Severe credit deleveraging & FII capitulation (Nifty -45%, Rupee slide).",
        "nifty_shock_pct": -45.0,
        "vix_shock_pts": 40.0,
        "rate_shock_bps": -75.0,
        "gold_shock_pct": 14.0,
        "sector_multipliers": {"Financials": 1.35, "Industrials": 1.25, "Auto": 1.30, "Energy": 1.15, "IT": 0.80, "FMCG": 0.50, "Commodities": -0.30, "Fixed Income": -0.01},
    },
    {
        "id": "rbi_hawkish",
        "name": "RBI Hawkish Surprise (+75 bps)",
        "category": "Macro",
        "description": "Unexpected tightening pressuring banks, NBFCs, auto, and capex equities.",
        "nifty_shock_pct": -7.5,
        "vix_shock_pts": 6.5,
        "rate_shock_bps": 75.0,
        "gold_shock_pct": -2.5,
        "sector_multipliers": {"Financials": 1.45, "Auto": 1.35, "Industrials": 1.20, "IT": 0.45, "Healthcare": 0.55, "FMCG": 0.65, "Commodities": 0.30, "Fixed Income": 0.05},
    },
    {
        "id": "fii_outflow",
        "name": "FII Outflow & INR -6% Slide",
        "category": "Macro",
        "description": "Dollar surge drives foreign institutional selling; IT/Pharma partially cushioned.",
        "nifty_shock_pct": -11.0,
        "vix_shock_pts": 9.0,
        "rate_shock_bps": 35.0,
        "gold_shock_pct": 6.5,
        "sector_multipliers": {"Financials": 1.30, "Energy": 1.05, "IT": 0.25, "Healthcare": 0.35, "Auto": 1.15, "Commodities": -0.55, "Fixed Income": 0.0},
    },
    {
        "id": "crude_spike",
        "name": "Crude Oil Spike (+35%)",
        "category": "Macro",
        "description": "Geopolitical energy shock widening India's CAD and inflation expectations.",
        "nifty_shock_pct": -9.0,
        "vix_shock_pts": 8.0,
        "rate_shock_bps": 50.0,
        "gold_shock_pct": 9.0,
        "sector_multipliers": {"Auto": 1.35, "Industrials": 1.15, "Financials": 1.15, "Energy": 0.70, "IT": 0.50, "FMCG": 0.90, "Commodities": -0.95, "Fixed Income": -0.01},
    },
    {
        "id": "election_vol",
        "name": "Election Event Volatility Spike",
        "category": "Volatility",
        "description": "Two-way intraday swing with sharp -6.5% gap-down and VIX jumping +15 pts.",
        "nifty_shock_pct": -6.5,
        "vix_shock_pts": 15.0,
        "rate_shock_bps": 10.0,
        "gold_shock_pct": 2.5,
        "sector_multipliers": {"Financials": 1.25, "Industrials": 1.35, "Auto": 1.10, "IT": 0.55, "Healthcare": 0.50, "FMCG": 0.45, "Commodities": -0.38, "Fixed Income": 0.0},
    },
]


def compute_portfolio_risk_snapshot(
    positions: List[Position],
    cash_inr: float,
    realized_pnl_inr: float,
    returns_df: pd.DataFrame,
    config: RiskConfig,
    equity_curve: List[float],
    day_pnl_inr: float = 0.0,
) -> Tuple[RiskSnapshot, Dict[str, float]]:
    """Compute Aladdin-style risk snapshot and per-symbol Component VaR (%)."""
    invested_inr = sum(p.market_value for p in positions)
    nav_inr = max(cash_inr + invested_inr, 1.0)
    unrealized_pnl_inr = sum(p.unrealized_pnl for p in positions)
    total_pnl_inr = realized_pnl_inr + unrealized_pnl_inr
    total_pnl_pct = ((nav_inr - config.initial_capital_inr) / max(config.initial_capital_inr, 1.0)) * 100.0
    day_pnl_pct = (day_pnl_inr / nav_inr) * 100.0
    gross_exposure_pct = (invested_inr / nav_inr) * 100.0

    # Sector & factor exposures
    sector_exposures: Dict[str, float] = {}
    factor_exposures: Dict[str, float] = {
        "market": 0.0,
        "momentum": 0.0,
        "quality": 0.0,
        "value": 0.0,
        "size": 0.0,
        "rates": 0.0,
    }
    component_var_map: Dict[str, float] = {}

    active_positions = [p for p in positions if p.quantity != 0 and p.symbol in returns_df.columns]
    if active_positions:
        weights_nav = np.array([p.market_value / nav_inr for p in active_positions], dtype=float)
        symbols = [p.symbol for p in active_positions]

        for p in active_positions:
            w = p.market_value / nav_inr
            sector_exposures[p.sector] = round(sector_exposures.get(p.sector, 0.0) + w * 100.0, 2)
            spec = UNIVERSE_BY_SYMBOL.get(p.symbol)
            if spec:
                for fk, fv in spec.factor_tilts.items():
                    if fk in factor_exposures:
                        factor_exposures[fk] += w * fv

        ret_mat = returns_df[symbols].dropna()
        if len(ret_mat) >= 20:
            cov_daily = ret_mat.cov().to_numpy(dtype=float)
            port_daily_ret = ret_mat.to_numpy(dtype=float) @ weights_nav
            port_daily_var = float(weights_nav.T @ cov_daily @ weights_nav)
            port_daily_vol = float(np.sqrt(max(port_daily_var, 1e-12)))
            port_vol_ann = port_daily_vol * np.sqrt(252)

            # Diversification ratio = weighted avg standalone vol / portfolio vol
            indiv_vols = np.sqrt(np.maximum(np.diag(cov_daily), 1e-12))
            div_ratio = float((weights_nav @ indiv_vols) / max(port_daily_vol, 1e-12))

            # Parametric VaR (normal)
            z95 = norm.ppf(0.95)
            z99 = norm.ppf(0.99)
            var_95_1d_pct = z95 * port_daily_vol * 100.0
            var_99_param_pct = z99 * port_daily_vol * 100.0

            # Historical VaR / CVaR (Expected Shortfall)
            hist_q99 = float(-np.percentile(port_daily_ret, 1))
            tail = port_daily_ret[port_daily_ret <= np.percentile(port_daily_ret, 1)]
            cvar_99_pct = float(-tail.mean() * 100.0) if len(tail) > 0 else max(var_99_param_pct * 1.15, hist_q99 * 100.0)
            var_99_1d_pct = max(var_99_param_pct, hist_q99 * 100.0)

            # Monte Carlo VaR (5,000 correlated scenarios)
            rng = np.random.default_rng(42)
            mean_vec = ret_mat.mean().to_numpy(dtype=float)
            # Ensure PSD covariance matrix
            eigvals, eigvecs = np.linalg.eigh(cov_daily)
            eigvals_clipped = np.maximum(eigvals, 1e-10)
            cov_psd = eigvecs @ np.diag(eigvals_clipped) @ eigvecs.T
            mc_draws = rng.multivariate_normal(mean_vec, cov_psd, size=5000)
            mc_port = mc_draws @ weights_nav
            var_99_mc_pct = float(max(0.0, -np.percentile(mc_port, 1) * 100.0))

            # Component VaR contribution (% of portfolio VaR)
            marginal_var = (cov_daily @ weights_nav) / max(port_daily_vol, 1e-12)
            comp_var_raw = weights_nav * marginal_var
            comp_total = float(comp_var_raw.sum())
            for i, sym in enumerate(symbols):
                component_var_map[sym] = round(float(comp_var_raw[i] / max(comp_total, 1e-12) * 100.0), 2)

            # Portfolio Beta vs NIFTY50
            if "NIFTY50" in returns_df.columns:
                aligned = pd.concat([pd.Series(port_daily_ret, index=ret_mat.index), returns_df["NIFTY50"]], axis=1).dropna()
                if len(aligned) >= 20:
                    cov_b = np.cov(aligned.iloc[:, 0], aligned.iloc[:, 1])[0, 1]
                    var_b = np.var(aligned.iloc[:, 1])
                    port_beta = float(cov_b / max(var_b, 1e-12))
                else:
                    port_beta = float(factor_exposures["market"])
            else:
                port_beta = float(factor_exposures["market"])

            # Sharpe / Sortino
            rf_daily = config.risk_free_rate / 252.0
            excess = port_daily_ret - rf_daily
            sharpe = float((excess.mean() / max(port_daily_ret.std(), 1e-9)) * np.sqrt(252))
            downside = excess[excess < 0]
            downside_std = float(np.sqrt(np.mean(downside ** 2))) if len(downside) > 0 else float(port_daily_ret.std())
            sortino = float((excess.mean() / max(downside_std, 1e-9)) * np.sqrt(252))
        else:
            port_vol_ann = 0.0
            var_95_1d_pct = var_99_1d_pct = var_99_mc_pct = cvar_99_pct = 0.0
            div_ratio = 1.0
            port_beta = float(factor_exposures["market"])
            sharpe = sortino = 0.0
    else:
        port_vol_ann = 0.0
        var_95_1d_pct = var_99_1d_pct = var_99_mc_pct = cvar_99_pct = 0.0
        div_ratio = 1.0
        port_beta = 0.0
        sharpe = sortino = 0.0

    # Drawdown from equity curve
    if len(equity_curve) >= 2:
        eq = np.array(equity_curve, dtype=float)
        running_max = np.maximum.accumulate(eq)
        dds = (eq - running_max) / np.maximum(running_max, 1e-9) * 100.0
        max_dd = float(abs(dds.min()))
        cur_dd = float(abs(dds[-1]))
        ann_ret = ((eq[-1] / max(eq[0], 1e-9)) ** (252 / max(len(eq), 1)) - 1.0) * 100.0
        calmar = float(ann_ret / max(max_dd, 0.5))
    else:
        max_dd = cur_dd = calmar = 0.0

    # Alerts & Circuit Breaker
    alerts: List[str] = []
    circuit_breaker = False
    if day_pnl_pct <= -config.max_daily_loss_pct:
        circuit_breaker = True
        alerts.append(f"CRITICAL: Daily loss limit breached ({day_pnl_pct:.2f}% vs -{config.max_daily_loss_pct:.2f}%).")
    if cur_dd >= config.max_drawdown_limit_pct:
        circuit_breaker = True
        alerts.append(f"CRITICAL: Max drawdown circuit breaker hit ({cur_dd:.2f}% vs {config.max_drawdown_limit_pct:.2f}%).")
    if var_99_1d_pct > config.max_portfolio_var_99_pct:
        alerts.append(f"WARNING: 99% 1-Day VaR ({var_99_1d_pct:.2f}%) exceeds cap ({config.max_portfolio_var_99_pct:.2f}%).")
    for sec, wt in sector_exposures.items():
        if wt > config.max_sector_exposure_pct:
            alerts.append(f"WARNING: Sector concentration in {sec} ({wt:.1f}%) exceeds {config.max_sector_exposure_pct:.1f}% cap.")

    snapshot = RiskSnapshot(
        nav_inr=round(nav_inr, 2),
        cash_inr=round(cash_inr, 2),
        invested_inr=round(invested_inr, 2),
        gross_exposure_pct=round(gross_exposure_pct, 2),
        realized_pnl_inr=round(realized_pnl_inr, 2),
        unrealized_pnl_inr=round(unrealized_pnl_inr, 2),
        total_pnl_inr=round(total_pnl_inr, 2),
        total_pnl_pct=round(total_pnl_pct, 2),
        day_pnl_inr=round(day_pnl_inr, 2),
        day_pnl_pct=round(day_pnl_pct, 2),
        var_95_1d_inr=round(nav_inr * var_95_1d_pct / 100.0, 2),
        var_95_1d_pct=round(var_95_1d_pct, 2),
        var_99_1d_inr=round(nav_inr * var_99_1d_pct / 100.0, 2),
        var_99_1d_pct=round(var_99_1d_pct, 2),
        var_99_mc_inr=round(nav_inr * var_99_mc_pct / 100.0, 2),
        var_99_mc_pct=round(var_99_mc_pct, 2),
        cvar_99_1d_inr=round(nav_inr * cvar_99_pct / 100.0, 2),
        cvar_99_1d_pct=round(cvar_99_pct, 2),
        var_99_10d_inr=round(nav_inr * var_99_1d_pct / 100.0 * np.sqrt(10), 2),
        portfolio_vol_ann_pct=round(port_vol_ann * 100.0, 2),
        portfolio_beta=round(port_beta, 3),
        sharpe_ratio=round(sharpe, 2),
        sortino_ratio=round(sortino, 2),
        calmar_ratio=round(calmar, 2),
        max_drawdown_pct=round(max_dd, 2),
        current_drawdown_pct=round(cur_dd, 2),
        diversification_ratio=round(div_ratio, 2),
        sector_exposures=sector_exposures,
        factor_exposures={k: round(v, 3) for k, v in factor_exposures.items()},
        circuit_breaker_triggered=circuit_breaker,
        alerts=alerts,
    )
    return snapshot, component_var_map


def run_stress_tests(positions: List[Position], nav_inr: float) -> List[StressScenarioResult]:
    """Run India-specific historical, macro, and volatility stress scenarios against live positions."""
    results: List[StressScenarioResult] = []
    nav = max(nav_inr, 1.0)
    for sc in STRESS_SCENARIOS:
        total_impact = 0.0
        worst_pos = "N/A"
        worst_impact = 0.0
        best_hedge = "Cash Buffer"
        best_impact = 0.0
        multipliers = sc["sector_multipliers"]

        for p in positions:
            if p.market_value <= 0:
                continue
            mult = multipliers.get(p.sector, p.beta)
            # Combine sector sensitivity and stock beta for realistic tail propagation
            shock_pct = sc["nifty_shock_pct"] * (0.55 * mult + 0.45 * p.beta)
            if p.sector == "Commodities":
                shock_pct = sc["gold_shock_pct"]
            elif p.sector == "Fixed Income":
                shock_pct = -sc["rate_shock_bps"] * 0.002  # liquid fund duration is near-zero

            impact_inr = p.market_value * (shock_pct / 100.0)
            total_impact += impact_inr
            if impact_inr < worst_impact:
                worst_impact = impact_inr
                worst_pos = p.symbol
            if impact_inr > best_impact:
                best_impact = impact_inr
                best_hedge = p.symbol

        impact_pct = (total_impact / nav) * 100.0
        if impact_pct <= -15.0:
            status = "BREACH"
        elif impact_pct <= -8.0:
            status = "WARNING"
        else:
            status = "PASS"

        results.append(
            StressScenarioResult(
                id=sc["id"],
                name=sc["name"],
                category=sc["category"],
                description=sc["description"],
                nifty_shock_pct=sc["nifty_shock_pct"],
                vix_shock_pts=sc["vix_shock_pts"],
                rate_shock_bps=sc["rate_shock_bps"],
                portfolio_impact_inr=round(total_impact, 2),
                portfolio_impact_pct=round(impact_pct, 2),
                worst_position=worst_pos,
                worst_position_impact_inr=round(worst_impact, 2),
                best_hedge=best_hedge,
                best_hedge_impact_inr=round(best_impact, 2),
                survival_status=status,
            )
        )
    return results


def compute_correlation_matrix(returns_df: pd.DataFrame, symbols: List[str]) -> Dict[str, Any]:
    """Compute correlation matrix for the heatmap."""
    cols = [s for s in symbols if s in returns_df.columns]
    if len(cols) < 2:
        return {"symbols": cols, "matrix": []}
    corr = returns_df[cols].corr().fillna(0.0).round(2)
    return {
        "symbols": cols,
        "matrix": corr.values.tolist(),
    }


def pre_trade_risk_check(
    symbol: str,
    side: Side,
    quantity: int,
    price: float,
    positions: List[Position],
    cash_inr: float,
    nav_inr: float,
    config: RiskConfig,
    circuit_breaker_active: bool = False,
) -> List[RiskCheckItem]:
    """Aladdin-style pre-trade risk gate executed before every paper/semi-auto order."""
    checks: List[RiskCheckItem] = []
    est_value = quantity * price
    spec = UNIVERSE_BY_SYMBOL.get(symbol)
    nav = max(nav_inr, 1.0)

    # 1. Circuit breaker
    checks.append(
        RiskCheckItem(
            rule="Circuit Breaker",
            passed=not (circuit_breaker_active and side == Side.BUY),
            detail="Active daily/drawdown limit blocks new BUY orders." if (circuit_breaker_active and side == Side.BUY) else "All circuit breakers clear.",
            severity="BLOCK" if (circuit_breaker_active and side == Side.BUY) else "INFO",
        )
    )

    # 2. Valid instrument & quantity
    checks.append(
        RiskCheckItem(
            rule="Order Sanity",
            passed=bool(spec) and quantity > 0 and price > 0,
            detail=f"{quantity} qty @ ₹{price:,.2f} (Est. ₹{est_value:,.0f})." if (spec and quantity > 0) else "Invalid symbol, quantity, or price.",
            severity="BLOCK" if (not spec or quantity <= 0 or price <= 0) else "INFO",
        )
    )

    if side == Side.BUY:
        # 3. Available cash
        has_cash = est_value <= cash_inr * 0.995
        checks.append(
            RiskCheckItem(
                rule="Buying Power",
                passed=has_cash,
                detail=f"Cash ₹{cash_inr:,.0f} vs Order ₹{est_value:,.0f}.",
                severity="BLOCK" if not has_cash else "INFO",
            )
        )

        # 4. Single-position concentration cap
        existing_val = sum(p.market_value for p in positions if p.symbol == symbol)
        new_weight = ((existing_val + est_value) / nav) * 100.0
        pos_ok = new_weight <= config.max_single_position_pct
        checks.append(
            RiskCheckItem(
                rule="Single Position Cap",
                passed=pos_ok,
                detail=f"Post-trade {symbol} weight {new_weight:.1f}% vs cap {config.max_single_position_pct:.1f}%.",
                severity="BLOCK" if not pos_ok else "INFO",
            )
        )

        # 5. Sector concentration cap
        sector = spec.sector if spec else "Unknown"
        sec_val = sum(p.market_value for p in positions if p.sector == sector)
        new_sec_wt = ((sec_val + est_value) / nav) * 100.0
        sec_ok = new_sec_wt <= config.max_sector_exposure_pct or sector in ("Fixed Income", "Commodities")
        checks.append(
            RiskCheckItem(
                rule="Sector Exposure Cap",
                passed=sec_ok,
                detail=f"Post-trade {sector} weight {new_sec_wt:.1f}% vs cap {config.max_sector_exposure_pct:.1f}%.",
                severity="WARN" if not sec_ok else "INFO",
            )
        )
    else:
        existing_qty = sum(p.quantity for p in positions if p.symbol == symbol)
        can_sell = existing_qty >= quantity
        checks.append(
            RiskCheckItem(
                rule="Holdings Check",
                passed=can_sell,
                detail=f"Holding {existing_qty} qty vs SELL {quantity} qty (cash-long paper mode).",
                severity="BLOCK" if not can_sell else "INFO",
            )
        )

    return checks
