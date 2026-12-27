"""True bar-by-bar 7-Gate High-Conviction Historical Backtester with Indian STT + DP charges.

Proves whether the exact A+_TRIGGER rules (Supertrend, MACD, RSI, ADX, Z-score, ATR stop,
trailing breakeven/profit-lock, R:R >= 2.0) carry a positive historical edge AFTER real fees.
"""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from app.adapters.indian_costs import calculate_indian_costs
from app.core.models import Segment, Side
from app.engine.indicators import _compute_adx, _compute_atr_series, _compute_rsi_series, _compute_supertrend


def run_seven_gate_backtest(
    ohlc_df: pd.DataFrame,
    symbol: str,
    segment: Segment = Segment.EQ_DELIVERY,
    initial_capital: float = 10_000.0,
    risk_per_trade_pct: float = 1.5,
    min_gates: int = 5,
    slippage_bps: float = 3.0,
    include_dp_charge: bool = True,
    market: str = "IN",
) -> Dict[str, Any]:
    """Replay exact entry, ATR stop-loss, trailing stop, and profit-target rules bar-by-bar."""
    if ohlc_df is None or len(ohlc_df) < 80:
        raise ValueError(f"Need at least 80 bars of OHLC history to backtest {symbol}.")

    df = ohlc_df.copy().sort_index()
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    macd_hist = (ema12 - ema26) - (ema12 - ema26).ewm(span=9, adjust=False).mean()
    rsi14 = _compute_rsi_series(close, 14)
    atr14 = _compute_atr_series(df, 14)
    adx14, _, _ = _compute_adx(df, 14)
    _, st_dir = _compute_supertrend(df, period=10, multiplier=3.0)
    sma20 = close.rolling(20, min_periods=1).mean()
    std20 = close.rolling(20, min_periods=1).std().replace(0.0, np.nan)
    z20 = ((close - sma20) / std20).fillna(0.0)

    equity = float(initial_capital)
    peak_eq = equity
    max_dd_pct = 0.0
    total_fees = 0.0

    in_pos = False
    qty = 0
    entry_px = 0.0
    entry_date = ""
    entry_cost = 0.0
    stop_loss = 0.0
    target = 0.0

    trades: List[Dict[str, Any]] = []
    monthly_pnl: Dict[str, float] = {}
    curve: List[Dict[str, Any]] = []

    n = len(df)
    for i in range(52, n):
        dt = df.index[i].strftime("%Y-%m-%d")
        month_key = df.index[i].strftime("%Y-%m")
        c = float(close.iloc[i])
        h = float(high.iloc[i])
        l = float(low.iloc[i])

        if in_pos:
            exit_reason = ""
            exit_px = c
            if l <= stop_loss:
                exit_px = stop_loss
                exit_reason = "STOP_LOSS"
            elif h >= target:
                exit_px = target
                exit_reason = "TARGET_HIT"
            elif int(st_dir.iloc[i - 1]) == -1 and c < entry_px * 1.01:
                exit_px = c
                exit_reason = "SUPERTREND_FLIP"
            else:
                # Trailing stop logic (matches live exit_triggers.py!)
                gain_pct = (c / max(entry_px, 1e-9) - 1.0) * 100.0
                if gain_pct >= 6.0:
                    stop_loss = max(stop_loss, round(entry_px * 1.03, 2))
                elif gain_pct >= 3.0:
                    stop_loss = max(stop_loss, round(entry_px * 1.004, 2))

            if exit_reason:
                sell_cost = calculate_indian_costs(
                    segment, Side.SELL, qty, exit_px, slippage_bps, include_dp_charge=include_dp_charge, market=market
                ).total_charges
                gross = (exit_px - entry_px) * qty
                net = gross - entry_cost - sell_cost
                equity = max(1.0, equity + net)
                total_fees += entry_cost + sell_cost
                monthly_pnl[month_key] = round(monthly_pnl.get(month_key, 0.0) + net, 2)
                trades.append(
                    {
                        "entry_date": entry_date,
                        "exit_date": dt,
                        "qty": qty,
                        "entry": round(entry_px, 2),
                        "exit": round(exit_px, 2),
                        "gross_pnl_inr": round(gross, 2),
                        "fees_inr": round(entry_cost + sell_cost, 2),
                        "net_pnl_inr": round(net, 2),
                        "return_pct": round(((exit_px / max(entry_px, 1e-9)) - 1.0) * 100.0, 2),
                        "reason": exit_reason,
                    }
                )
                in_pos = False
                qty = 0

        else:
            # Evaluate gates using bar i-1 (strictly no look-ahead bias!)
            gates = 0
            if int(st_dir.iloc[i - 1]) == 1 and float(ema12.iloc[i - 1]) >= float(ema26.iloc[i - 1]):
                gates += 1
            if float(macd_hist.iloc[i - 1]) >= 0:
                gates += 1
            if 36 <= float(rsi14.iloc[i - 1]) <= 68 and float(z20.iloc[i - 1]) <= 2.0:
                gates += 1
            if float(adx14.iloc[i - 1]) >= 18.0:
                gates += 1
            if float(close.iloc[i - 1]) > float(ema50.iloc[i - 1]):
                gates += 1
            atr_val = max(float(atr14.iloc[i - 1]), c * 0.015)
            stop_dist = max(atr_val * 1.5, c * 0.015)
            target_dist = stop_dist * 2.25
            # Check fee hurdle gate
            buy_c1 = calculate_indian_costs(segment, Side.BUY, 1, c, slippage_bps, include_dp_charge=include_dp_charge, market=market).total_charges
            sell_c1 = calculate_indian_costs(segment, Side.SELL, 1, c + target_dist, slippage_bps, include_dp_charge=include_dp_charge, market=market).total_charges
            if target_dist >= (buy_c1 + sell_c1) * 3.0:
                gates += 1

            if gates >= min_gates:
                risk_inr = max(equity * (risk_per_trade_pct / 100.0), 100.0)
                q_risk = int(risk_inr / max(stop_dist, 1e-6))
                q_cash = int((equity * 0.95) / max(c, 1e-6))
                cand_qty = min(q_risk, q_cash)
                if cand_qty >= 1:
                    qty = cand_qty
                    entry_px = c
                    entry_date = dt
                    entry_cost = calculate_indian_costs(
                        segment, Side.BUY, qty, entry_px, slippage_bps, include_dp_charge=include_dp_charge, market=market
                    ).total_charges
                    stop_loss = round(max(0.05, entry_px - stop_dist), 2)
                    target = round(entry_px + target_dist, 2)
                    in_pos = True

        mark_eq = equity + ((c - entry_px) * qty if in_pos else 0.0)
        peak_eq = max(peak_eq, mark_eq)
        dd = ((mark_eq - peak_eq) / max(peak_eq, 1e-9)) * 100.0
        max_dd_pct = max(max_dd_pct, abs(dd))
        if (i - 52) % max(1, (n - 52) // 100) == 0 or i == n - 1:
            curve.append({"date": dt, "equity_inr": round(mark_eq, 2)})

    # Summary statistics
    wins = [t["net_pnl_inr"] for t in trades if t["net_pnl_inr"] > 0]
    losses = [t["net_pnl_inr"] for t in trades if t["net_pnl_inr"] <= 0]
    n_trades = len(trades)
    win_rate = (len(wins) / max(n_trades, 1)) * 100.0 if n_trades else 0.0
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = (gross_profit / max(gross_loss, 1e-9)) if gross_loss > 0 else (9.99 if gross_profit > 0 else 0.0)
    net_pnl = equity - initial_capital
    expectancy = net_pnl / max(n_trades, 1) if n_trades else 0.0

    max_consec_losses = 0
    cur_losses = 0
    for t in trades:
        if t["net_pnl_inr"] <= 0:
            cur_losses += 1
            max_consec_losses = max(max_consec_losses, cur_losses)
        else:
            cur_losses = 0

    if n_trades < 5:
        edge_status = "INSUFFICIENT_TRADES"
    elif profit_factor >= 1.3 and expectancy > 0:
        edge_status = "EDGE_VERIFIED"
    elif profit_factor >= 1.0 and expectancy > 0:
        edge_status = "BORDERLINE"
    else:
        edge_status = "NO_EDGE_FILTERED"

    return {
        "symbol": symbol.upper(),
        "bars_tested": n - 52,
        "start_date": df.index[52].strftime("%Y-%m-%d"),
        "end_date": df.index[-1].strftime("%Y-%m-%d"),
        "initial_capital_inr": round(initial_capital, 2),
        "final_equity_inr": round(equity, 2),
        "net_pnl_inr": round(net_pnl, 2),
        "total_return_pct": round((net_pnl / max(initial_capital, 1e-9)) * 100.0, 2),
        "total_trades": n_trades,
        "win_rate_pct": round(win_rate, 1),
        "profit_factor": round(min(profit_factor, 9.99), 2),
        "expectancy_per_trade_inr": round(expectancy, 2),
        "avg_win_inr": round(sum(wins) / len(wins), 2) if wins else 0.0,
        "avg_loss_inr": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "max_consecutive_losses": max_consec_losses,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "total_fees_inr": round(total_fees, 2),
        "dp_charges_included": include_dp_charge and market.upper() == "IN",
        "edge_status": edge_status,
        "monthly_pnl": [{"month": k, "pnl_inr": v} for k, v in sorted(monthly_pnl.items())],
        "curve": curve,
        "recent_trades": trades[-25:][::-1],
    }
