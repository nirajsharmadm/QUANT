"""Free intraday/short-term opportunity scanner (momentum burst, mean-reversion extremes, ATR expansion)."""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from app.core.models import Quote
from app.core.universe import TRADABLE_SYMBOLS, UNIVERSE_BY_SYMBOL


def run_intraday_scanner(
    prices_df: pd.DataFrame,
    ohlc_history: Dict[str, pd.DataFrame],
    quotes: Dict[str, Quote],
) -> List[Dict[str, Any]]:
    """Scan Indian equities & ETFs for actionable volatility-breakout and mean-reversion setups."""
    results: List[Dict[str, Any]] = []

    for sym in TRADABLE_SYMBOLS:
        if sym not in prices_df.columns or sym not in quotes:
            continue
        spec = UNIVERSE_BY_SYMBOL[sym]
        close = prices_df[sym].dropna()
        if len(close) < 25:
            continue

        q = quotes[sym]
        ltp = float(q.ltp)
        sma20 = float(close.tail(20).mean())
        std20 = float(close.tail(20).std())
        z_score = (ltp - sma20) / max(std20, 1e-9)

        rets_5d = float(close.iloc[-1] / close.iloc[-6] - 1.0) * 100.0 if len(close) >= 6 else 0.0
        vol_5d = float(close.pct_change().dropna().tail(5).std() * np.sqrt(252) * 100.0)
        vol_20d = float(close.pct_change().dropna().tail(20).std() * np.sqrt(252) * 100.0)
        vol_ratio = round(vol_5d / max(vol_20d, 1e-6), 2)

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
            atr_pct = (float(tr.tail(14).mean()) / max(ltp, 1e-9)) * 100.0
            day_range_pct = ((q.high - q.low) / max(ltp, 1e-9)) * 100.0
            range_expansion = round(day_range_pct / max(atr_pct, 0.1), 2)
        else:
            atr_pct = 1.8
            range_expansion = 1.0

        # Setup classification
        if z_score >= 1.25 and rets_5d > 1.0:
            setup = "BREAKOUT_MOMENTUM"
            bias = "BULLISH"
        elif z_score <= -1.35:
            setup = "OVERSOLD_BOUNCE"
            bias = "MEAN_REV_LONG"
        elif z_score >= 1.8:
            setup = "OVERBOUGHT_FADE"
            bias = "MEAN_REV_TRIM"
        elif range_expansion >= 1.25 or vol_ratio >= 1.25:
            setup = "VOL_EXPANSION"
            bias = "WATCH"
        else:
            setup = "CONSOLIDATION"
            bias = "NEUTRAL"

        heat_score = round(
            float(np.clip(abs(z_score) * 28.0 + max(0.0, vol_ratio - 0.8) * 30.0 + abs(rets_5d) * 4.5, 5.0, 99.0)),
            1,
        )

        results.append(
            {
                "symbol": sym,
                "name": spec.name,
                "sector": spec.sector,
                "ltp": round(ltp, 2),
                "day_change_pct": round(q.change_pct, 2),
                "ret_5d_pct": round(rets_5d, 2),
                "z_score_20": round(z_score, 2),
                "atr_pct": round(atr_pct, 2),
                "vol_ratio_5_20": vol_ratio,
                "range_expansion": range_expansion,
                "setup": setup,
                "bias": bias,
                "heat_score": heat_score,
            }
        )

    results.sort(key=lambda r: r["heat_score"], reverse=True)
    return results
