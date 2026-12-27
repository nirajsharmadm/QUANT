"""Vectorized walk-forward strategy backtester with realistic Indian transaction costs."""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from app.adapters.indian_costs import calculate_indian_costs
from app.core.models import Segment, Side


def run_backtest(
    prices_df: pd.DataFrame,
    strategy: str = "momentum_rotation",
    initial_capital: float = 1_000_000.0,
    lookback: int = 20,
    top_n: int = 4,
    risk_free_rate: float = 0.0675,
    slippage_bps: float = 3.0,
) -> Dict[str, Any]:
    """Run a realistic daily-rebalanced Indian market strategy backtest vs NIFTY 50 benchmark."""
    tradable = [c for c in prices_df.columns if c not in ("NIFTY50", "BANKNIFTY")]
    px = prices_df[tradable].dropna()
    bench = prices_df["NIFTY50"].reindex(px.index).ffill() if "NIFTY50" in prices_df.columns else px.mean(axis=1)
    rets = px.pct_change().fillna(0.0)
    bench_rets = bench.pct_change().fillna(0.0)

    n_days = len(px)
    if n_days < lookback + 10:
        raise ValueError("Not enough historical bars for the requested lookback window.")

    equity = np.full(n_days, initial_capital, dtype=float)
    bench_eq = np.full(n_days, initial_capital, dtype=float)
    prev_weights = np.zeros(len(tradable), dtype=float)
    total_costs = 0.0
    trade_count = 0

    for t in range(1, n_days):
        # Compute target weights based on information up to t-1 (strictly no look-ahead bias!)
        if t < lookback:
            target_w = np.zeros(len(tradable), dtype=float)
            target_w[:] = 1.0 / len(tradable)
        elif t % 5 == 0:  # Weekly rebalance to match weekly/monthly return objective & reduce STT churn
            window_ret = (px.iloc[t - 1] / px.iloc[t - 1 - lookback] - 1.0).to_numpy(dtype=float)
            vols = rets.iloc[max(0, t - lookback) : t].std().to_numpy(dtype=float)
            vols = np.maximum(vols, 1e-4)

            if strategy == "mean_reversion":
                scores = -window_ret / vols
            elif strategy == "risk_parity":
                scores = 1.0 / vols
            else:  # momentum_rotation (risk-adjusted momentum)
                scores = window_ret / vols

            target_w = np.zeros(len(tradable), dtype=float)
            if strategy == "risk_parity":
                inv = 1.0 / vols
                target_w = inv / inv.sum()
            else:
                top_idx = np.argsort(scores)[-min(top_n, len(tradable)) :]
                inv_vol_sub = 1.0 / vols[top_idx]
                target_w[top_idx] = inv_vol_sub / inv_vol_sub.sum()
        else:
            target_w = prev_weights.copy()

        # Apply Indian transaction costs on turnover
        delta_w = np.abs(target_w - prev_weights)
        turnover_inr = float(delta_w.sum() * equity[t - 1])
        day_cost = 0.0
        if turnover_inr > 100.0:
            cost_info = calculate_indian_costs(
                segment=Segment.EQ_DELIVERY,
                side=Side.BUY,
                quantity=1,
                price=turnover_inr,
                slippage_bps=slippage_bps,
            )
            day_cost = cost_info.total_charges
            total_costs += day_cost
            trade_count += int((delta_w > 0.01).sum())

        port_r = float(target_w @ rets.iloc[t].to_numpy(dtype=float))
        equity[t] = max(1.0, (equity[t - 1] - day_cost) * (1.0 + port_r))
        bench_eq[t] = max(1.0, bench_eq[t - 1] * (1.0 + float(bench_rets.iloc[t])))
        prev_weights = target_w

    eq_s = pd.Series(equity, index=px.index)
    b_s = pd.Series(bench_eq, index=px.index)
    daily_r = eq_s.pct_change().dropna()
    b_daily_r = b_s.pct_change().dropna()

    years = max(n_days / 252.0, 0.05)
    cagr = ((eq_s.iloc[-1] / initial_capital) ** (1.0 / years) - 1.0) * 100.0
    bench_cagr = ((b_s.iloc[-1] / initial_capital) ** (1.0 / years) - 1.0) * 100.0
    ann_vol = float(daily_r.std() * np.sqrt(252) * 100.0)
    rf_d = risk_free_rate / 252.0
    excess = daily_r - rf_d
    sharpe = float((excess.mean() / max(daily_r.std(), 1e-9)) * np.sqrt(252))
    down = excess[excess < 0]
    down_std = float(np.sqrt(np.mean(down ** 2))) if len(down) > 0 else float(daily_r.std())
    sortino = float((excess.mean() / max(down_std, 1e-9)) * np.sqrt(252))

    running_max = np.maximum.accumulate(equity)
    drawdowns = (equity - running_max) / np.maximum(running_max, 1e-9) * 100.0
    max_dd = float(abs(drawdowns.min()))
    win_rate = float((daily_r > 0).mean() * 100.0)
    calmar = float(cagr / max(max_dd, 0.5))

    # Downsample chart points slightly if long for snappy UI rendering
    step = max(1, n_days // 120)
    curve: List[Dict[str, Any]] = []
    for i in range(0, n_days, step):
        curve.append(
            {
                "date": px.index[i].strftime("%Y-%m-%d"),
                "strategy_inr": round(float(equity[i]), 2),
                "benchmark_inr": round(float(bench_eq[i]), 2),
                "drawdown_pct": round(float(drawdowns[i]), 2),
            }
        )
    if curve[-1]["date"] != px.index[-1].strftime("%Y-%m-%d"):
        curve.append(
            {
                "date": px.index[-1].strftime("%Y-%m-%d"),
                "strategy_inr": round(float(equity[-1]), 2),
                "benchmark_inr": round(float(bench_eq[-1]), 2),
                "drawdown_pct": round(float(drawdowns[-1]), 2),
            }
        )

    return {
        "strategy": strategy,
        "lookback": lookback,
        "top_n": top_n,
        "initial_capital_inr": round(initial_capital, 2),
        "final_equity_inr": round(float(equity[-1]), 2),
        "benchmark_final_inr": round(float(bench_eq[-1]), 2),
        "total_return_pct": round(float((equity[-1] / initial_capital - 1.0) * 100.0), 2),
        "cagr_pct": round(float(cagr), 2),
        "benchmark_cagr_pct": round(float(bench_cagr), 2),
        "alpha_pct": round(float(cagr - bench_cagr), 2),
        "annual_vol_pct": round(ann_vol, 2),
        "sharpe_ratio": round(sharpe, 2),
        "sortino_ratio": round(sortino, 2),
        "calmar_ratio": round(calmar, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "win_rate_pct": round(win_rate, 1),
        "total_costs_inr": round(total_costs, 2),
        "trade_count": trade_count,
        "curve": curve,
    }
