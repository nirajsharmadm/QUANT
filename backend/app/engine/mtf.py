"""Multi-Timeframe (MTF) Confluence Engine (15m / 1h / Daily / Weekly)."""

from __future__ import annotations

from typing import Any, Dict, List
import pandas as pd

from app.engine.indicators import compute_full_indicators


def _tf_summary(df: pd.DataFrame, symbol: str, label: str) -> Dict[str, Any]:
    if df is None or len(df) < 25:
        return {
            "timeframe": label,
            "available": False,
            "verdict": "N/A",
            "supertrend_dir": "—",
            "rsi_14": 50.0,
            "macd_hist": 0.0,
            "trend_bias": "NEUTRAL",
        }
    ind = compute_full_indicators(df, symbol, tail=30)
    latest = ind["latest"]
    st = str(latest["supertrend_dir"])
    ema_bull = float(latest["ema9"]) >= float(latest["ema21"])
    if st == "BULL" and ema_bull:
        bias = "BULL"
    elif st == "BEAR" and not ema_bull:
        bias = "BEAR"
    else:
        bias = "NEUTRAL"

    return {
        "timeframe": label,
        "available": True,
        "verdict": ind["verdict"],
        "supertrend_dir": st,
        "rsi_14": latest["rsi_14"],
        "macd_hist": latest["macd_hist"],
        "adx_14": latest["adx_14"],
        "trend_bias": bias,
    }


def compute_mtf_confluence(
    symbol: str,
    daily_ohlc: pd.DataFrame,
    intraday_15m_bars: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Evaluate directional confluence across 15m, Daily, and Weekly timeframes."""
    frames: List[Dict[str, Any]] = []

    # 1. 15m Intraday (if available)
    if intraday_15m_bars and len(intraday_15m_bars) >= 25:
        idf = pd.DataFrame(intraday_15m_bars)
        idf["date"] = pd.to_datetime(idf["date"])
        idf = idf.set_index("date").sort_index()
        frames.append(_tf_summary(idf, symbol, "15m"))
    else:
        frames.append(
            {
                "timeframe": "15m",
                "available": False,
                "verdict": "UNAVAILABLE",
                "supertrend_dir": "—",
                "rsi_14": 50.0,
                "macd_hist": 0.0,
                "trend_bias": "NEUTRAL",
            }
        )

    # 2. Daily
    frames.append(_tf_summary(daily_ohlc, symbol, "1D"))

    # 3. Weekly (resampled cleanly from daily OHLC)
    if daily_ohlc is not None and len(daily_ohlc) >= 60:
        wdf = (
            daily_ohlc.resample("W")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
            .dropna()
        )
        frames.append(_tf_summary(wdf, symbol, "1W"))
    else:
        frames.append(
            {
                "timeframe": "1W",
                "available": False,
                "verdict": "N/A",
                "supertrend_dir": "—",
                "rsi_14": 50.0,
                "macd_hist": 0.0,
                "trend_bias": "NEUTRAL",
            }
        )

    available = [f for f in frames if f["available"]]
    bull_count = sum(1 for f in available if f["trend_bias"] == "BULL")
    bear_count = sum(1 for f in available if f["trend_bias"] == "BEAR")
    total = max(len(available), 1)

    if bull_count == total and total >= 2:
        overall = "STRONG_BULL"
    elif bull_count > bear_count:
        overall = "BULL"
    elif bear_count == total and total >= 2:
        overall = "STRONG_BEAR"
    elif bear_count > bull_count:
        overall = "BEAR"
    else:
        overall = "MIXED"

    return {
        "symbol": symbol.upper(),
        "overall_alignment": overall,
        "bull_timeframes": bull_count,
        "bear_timeframes": bear_count,
        "total_timeframes": len(available),
        "timeframes": frames,
    }
