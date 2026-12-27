"""Institutional portfolio optimizer (Equal Weight, Risk Parity, Min Variance, Max Sharpe)."""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd
from scipy.optimize import minimize

from app.core.universe import UNIVERSE_BY_SYMBOL


def optimize_portfolio(
    returns_df: pd.DataFrame,
    symbols: List[str],
    method: str = "max_sharpe",
    risk_free_rate: float = 0.0675,
    max_weight: float = 0.25,
) -> Dict[str, Any]:
    """Compute optimal long-only portfolio weights under institutional weight caps."""
    cols = [s for s in symbols if s in returns_df.columns]
    if len(cols) < 2:
        raise ValueError("At least 2 valid symbols are required for portfolio optimization.")

    ret = returns_df[cols].dropna()
    mu = ret.mean().to_numpy(dtype=float) * 252.0
    cov = ret.cov().to_numpy(dtype=float) * 252.0
    # Light ridge regularization for numerical stability
    cov = cov + np.eye(len(cols)) * 1e-6
    n = len(cols)
    cap = max(min(float(max_weight), 1.0), 1.0 / n + 0.01)

    def port_stats(w: np.ndarray) -> tuple[float, float, float]:
        r = float(w @ mu)
        v = float(np.sqrt(max(w.T @ cov @ w, 1e-12)))
        s = (r - risk_free_rate) / max(v, 1e-9)
        return r, v, s

    if method == "equal_weight":
        weights = np.full(n, 1.0 / n)
    elif method == "risk_parity":
        vols = np.sqrt(np.maximum(np.diag(cov), 1e-10))
        inv = 1.0 / vols
        raw = inv / inv.sum()
        weights = np.minimum(raw, cap)
        weights = weights / weights.sum()
    else:
        w0 = np.full(n, 1.0 / n)
        bounds = [(0.0, cap) for _ in range(n)]
        constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]

        if method == "min_variance":
            obj = lambda w: float(w.T @ cov @ w)
        else:  # max_sharpe
            def obj(w: np.ndarray) -> float:
                r, v, _ = port_stats(w)
                return -((r - risk_free_rate) / max(v, 1e-9))

        res = minimize(obj, w0, method="SLSQP", bounds=bounds, constraints=constraints)
        weights = res.x if res.success else w0
        weights = np.maximum(weights, 0.0)
        weights = weights / max(weights.sum(), 1e-9)

    exp_ret, exp_vol, sharpe = port_stats(weights)
    # Risk contribution per asset
    marginal = (cov @ weights) / max(exp_vol, 1e-9)
    rc = (weights * marginal)
    rc_pct = (rc / max(rc.sum(), 1e-9)) * 100.0

    allocations = []
    for i, sym in enumerate(cols):
        spec = UNIVERSE_BY_SYMBOL.get(sym)
        allocations.append(
            {
                "symbol": sym,
                "name": spec.name if spec else sym,
                "sector": spec.sector if spec else "Other",
                "weight_pct": round(float(weights[i] * 100.0), 2),
                "risk_contribution_pct": round(float(rc_pct[i]), 2),
                "expected_return_pct": round(float(mu[i] * 100.0), 2),
                "annual_vol_pct": round(float(np.sqrt(max(cov[i, i], 1e-12)) * 100.0), 2),
            }
        )
    allocations.sort(key=lambda a: a["weight_pct"], reverse=True)

    return {
        "method": method,
        "expected_return_pct": round(exp_ret * 100.0, 2),
        "expected_vol_pct": round(exp_vol * 100.0, 2),
        "expected_sharpe": round(sharpe, 2),
        "allocations": allocations,
    }
