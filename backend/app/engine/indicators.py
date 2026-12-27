"""Full-scale institutional technical indicators, candlestick patterns, pivots, and order-book depth engine."""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd


def _safe_float(val: Any, default: float = 0.0, digits: int = 2) -> float:
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return default
        return round(f, digits)
    except Exception:
        return default


def _compute_rsi_series(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1.0 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1.0 / period, adjust=False).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def _compute_atr_series(df: pd.DataFrame, period: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False).mean().bfill()


def _compute_adx(df: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    high = df["high"]
    low = df["low"]
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    atr = _compute_atr_series(df, period).replace(0.0, np.nan)
    plus_di = 100.0 * (pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr)
    minus_di = 100.0 * (pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr)

    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan))
    adx = dx.ewm(alpha=1.0 / period, adjust=False).mean()
    return adx.fillna(20.0), plus_di.fillna(20.0), minus_di.fillna(20.0)


def _compute_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> tuple[pd.Series, pd.Series]:
    """Compute classic Supertrend line and direction (+1 BULL, -1 BEAR)."""
    atr = _compute_atr_series(df, period)
    hl2 = (df["high"] + df["low"]) / 2.0
    basic_ub = hl2 + multiplier * atr
    basic_lb = hl2 - multiplier * atr

    n = len(df)
    final_ub = basic_ub.to_numpy(dtype=float).copy()
    final_lb = basic_lb.to_numpy(dtype=float).copy()
    close = df["close"].to_numpy(dtype=float)
    st = np.zeros(n, dtype=float)
    direction = np.ones(n, dtype=int)

    for i in range(1, n):
        final_ub[i] = (
            basic_ub.iloc[i]
            if (basic_ub.iloc[i] < final_ub[i - 1] or close[i - 1] > final_ub[i - 1])
            else final_ub[i - 1]
        )
        final_lb[i] = (
            basic_lb.iloc[i]
            if (basic_lb.iloc[i] > final_lb[i - 1] or close[i - 1] < final_lb[i - 1])
            else final_lb[i - 1]
        )
        if direction[i - 1] == -1 and close[i] > final_ub[i - 1]:
            direction[i] = 1
        elif direction[i - 1] == 1 and close[i] < final_lb[i - 1]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
        st[i] = final_lb[i] if direction[i] == 1 else final_ub[i]

    st[0] = final_lb[0]
    return pd.Series(st, index=df.index), pd.Series(direction, index=df.index)


def _detect_candlestick_patterns(df: pd.DataFrame) -> List[Dict[str, str]]:
    """Detect classic actionable candlestick patterns on the latest bars."""
    patterns: List[Dict[str, str]] = []
    if len(df) < 3:
        return patterns

    o1, h1, l1, c1 = [float(df[k].iloc[-2]) for k in ("open", "high", "low", "close")]
    o2, h2, l2, c2 = [float(df[k].iloc[-1]) for k in ("open", "high", "low", "close")]
    o0, h0, l0, c0 = [float(df[k].iloc[-3]) for k in ("open", "high", "low", "close")]

    body1 = abs(c1 - o1)
    body2 = abs(c2 - o2)
    range2 = max(h2 - l2, 1e-6)
    upper_wick2 = h2 - max(o2, c2)
    lower_wick2 = min(o2, c2) - l2

    # Doji
    if body2 / range2 < 0.12:
        patterns.append({"name": "Doji", "bias": "NEUTRAL", "meaning": "Indecision candle — watch breakout above high or below low."})
    # Hammer
    if lower_wick2 > 2.0 * body2 and upper_wick2 < 0.4 * max(body2, range2 * 0.15) and c2 >= o2 * 0.998:
        patterns.append({"name": "Hammer", "bias": "BULLISH", "meaning": "Strong lower-wick rejection signaling potential demand bounce."})
    # Shooting Star
    if upper_wick2 > 2.0 * body2 and lower_wick2 < 0.4 * max(body2, range2 * 0.15) and c2 <= o2 * 1.002:
        patterns.append({"name": "Shooting Star", "bias": "BEARISH", "meaning": "Upper-wick rejection warning of supply/profit booking."})
    # Bullish Engulfing
    if c1 < o1 and c2 > o2 and c2 >= o1 and o2 <= c1 and body2 > body1:
        patterns.append({"name": "Bullish Engulfing", "bias": "BULLISH", "meaning": "Buyers completely engulfed prior red session — strong reversal signal."})
    # Bearish Engulfing
    if c1 > o1 and c2 < o2 and o2 >= c1 and c2 <= o1 and body2 > body1:
        patterns.append({"name": "Bearish Engulfing", "bias": "BEARISH", "meaning": "Sellers engulfed prior green session — tighten stop or trim."})
    # Strong Marubozu
    if body2 / range2 > 0.78:
        if c2 > o2:
            patterns.append({"name": "Bullish Marubozu", "bias": "BULLISH", "meaning": "Full-bodied buying conviction into close."})
        else:
            patterns.append({"name": "Bearish Marubozu", "bias": "BEARISH", "meaning": "Full-bodied selling pressure into close."})
    # Morning Star (3-candle bullish reversal)
    if c0 < o0 and abs(c1 - o1) < abs(c0 - o0) * 0.45 and c2 > o2 and c2 > (o0 + c0) / 2.0:
        patterns.append({"name": "Morning Star", "bias": "BULLISH", "meaning": "3-bar bottom reversal structure confirmed by close above midpoint."})
    # Evening Star (3-candle bearish reversal)
    if c0 > o0 and abs(c1 - o1) < abs(c0 - o0) * 0.45 and c2 < o2 and c2 < (o0 + c0) / 2.0:
        patterns.append({"name": "Evening Star", "bias": "BEARISH", "meaning": "3-bar top reversal structure warning of downside follow-through."})

    return patterns


def compute_full_indicators(df: pd.DataFrame, symbol: str, tail: int = 90) -> Dict[str, Any]:
    """Compute complete multi-family indicator suite, pivots, patterns, and TradingView-style summary."""
    if df is None or len(df) < 25:
        raise ValueError(f"Insufficient OHLC history for {symbol}.")

    data = df.copy().sort_index()
    close = data["close"].astype(float)
    high = data["high"].astype(float)
    low = data["low"].astype(float)
    volume = data["volume"].astype(float).clip(lower=1.0)

    # Trend indicators
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()
    sma20 = close.rolling(20, min_periods=1).mean()
    sma50 = close.rolling(50, min_periods=1).mean()
    sma200 = close.rolling(200, min_periods=1).mean()
    supertrend, st_dir = _compute_supertrend(data, period=10, multiplier=3.0)
    adx, plus_di, minus_di = _compute_adx(data, period=14)

    # Ichimoku Cloud
    tenkan = (high.rolling(9, min_periods=1).max() + low.rolling(9, min_periods=1).min()) / 2.0
    kijun = (high.rolling(26, min_periods=1).max() + low.rolling(26, min_periods=1).min()) / 2.0
    senkou_a = (tenkan + kijun) / 2.0
    senkou_b = (high.rolling(52, min_periods=1).max() + low.rolling(52, min_periods=1).min()) / 2.0

    # Momentum indicators
    rsi14 = _compute_rsi_series(close, 14)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    macd_signal = macd.ewm(span=9, adjust=False).mean()
    macd_hist = macd - macd_signal

    low14 = low.rolling(14, min_periods=1).min()
    high14 = high.rolling(14, min_periods=1).max()
    denom14 = (high14 - low14).replace(0.0, np.nan)
    stoch_k = (((close - low14) / denom14) * 100.0).fillna(50.0)
    stoch_d = stoch_k.rolling(3, min_periods=1).mean()
    williams_r = (((high14 - close) / denom14) * -100.0).fillna(-50.0)

    tp = (high + low + close) / 3.0
    tp_sma20 = tp.rolling(20, min_periods=1).mean()
    mad20 = (tp - tp_sma20).abs().rolling(20, min_periods=1).mean().replace(0.0, np.nan)
    cci20 = ((tp - tp_sma20) / (0.015 * mad20)).fillna(0.0)
    roc10 = (close.pct_change(10) * 100.0).fillna(0.0)

    # Money Flow Index (MFI 14)
    raw_mf = tp * volume
    tp_diff = tp.diff()
    pos_mf = pd.Series(np.where(tp_diff > 0, raw_mf, 0.0), index=data.index).rolling(14, min_periods=1).sum()
    neg_mf = pd.Series(np.where(tp_diff < 0, raw_mf, 0.0), index=data.index).rolling(14, min_periods=1).sum()
    mfr = pos_mf / neg_mf.replace(0.0, np.nan)
    mfi14 = (100.0 - (100.0 / (1.0 + mfr))).fillna(50.0)

    # Volatility & Squeeze
    atr14 = _compute_atr_series(data, 14)
    std20 = close.rolling(20, min_periods=1).std().fillna(0.0)
    bb_upper = sma20 + 2.0 * std20
    bb_lower = sma20 - 2.0 * std20
    bb_width_pct = ((bb_upper - bb_lower) / sma20.replace(0.0, np.nan) * 100.0).fillna(0.0)
    bb_pct_b = ((close - bb_lower) / (bb_upper - bb_lower).replace(0.0, np.nan) * 100.0).fillna(50.0)

    kc_upper = ema21 + 1.5 * atr14
    kc_lower = ema21 - 1.5 * atr14
    squeeze_on = bool(bb_upper.iloc[-1] < kc_upper.iloc[-1] and bb_lower.iloc[-1] > kc_lower.iloc[-1])

    # Volume & VWAP
    obv = (np.sign(close.diff().fillna(0.0)) * volume).cumsum()
    obv_slope_10 = float(obv.iloc[-1] - obv.iloc[-11]) if len(obv) >= 11 else 0.0
    avg_vol20 = float(volume.tail(20).mean())
    rvol = float(volume.iloc[-1] / max(avg_vol20, 1.0))
    vwap_20 = (tp * volume).rolling(20, min_periods=1).sum() / volume.rolling(20, min_periods=1).sum()

    # Standard & Camarilla Pivot Points from previous session
    p_h = float(high.iloc[-2]) if len(high) >= 2 else float(high.iloc[-1])
    p_l = float(low.iloc[-2]) if len(low) >= 2 else float(low.iloc[-1])
    p_c = float(close.iloc[-2]) if len(close) >= 2 else float(close.iloc[-1])
    pp = (p_h + p_l + p_c) / 3.0
    pr = p_h - p_l
    pivots = {
        "standard": {
            "pp": round(pp, 2),
            "r1": round(2 * pp - p_l, 2),
            "r2": round(pp + pr, 2),
            "r3": round(p_h + 2 * (pp - p_l), 2),
            "s1": round(2 * pp - p_h, 2),
            "s2": round(pp - pr, 2),
            "s3": round(p_l - 2 * (p_h - pp), 2),
        },
        "camarilla": {
            "r4": round(p_c + pr * 1.1 / 2.0, 2),
            "r3": round(p_c + pr * 1.1 / 4.0, 2),
            "s3": round(p_c - pr * 1.1 / 4.0, 2),
            "s4": round(p_c - pr * 1.1 / 2.0, 2),
        },
    }

    # Support / Resistance (20-day & 52-week structure)
    sr = {
        "support_20d": round(float(low.tail(20).min()), 2),
        "resistance_20d": round(float(high.tail(20).max()), 2),
        "high_52w": round(float(high.tail(252).max()), 2),
        "low_52w": round(float(low.tail(252).min()), 2),
        "dist_from_52w_high_pct": round(((float(close.iloc[-1]) / max(float(high.tail(252).max()), 1e-9)) - 1.0) * 100.0, 2),
    }

    # Latest indicator snapshot + TradingView-style summary meter
    ltp = float(close.iloc[-1])
    ma_votes = {"buy": 0, "neutral": 0, "sell": 0}
    for ma_val in (ema9.iloc[-1], ema21.iloc[-1], ema50.iloc[-1], ema200.iloc[-1], sma20.iloc[-1], sma50.iloc[-1], sma200.iloc[-1], vwap_20.iloc[-1]):
        if ltp > float(ma_val) * 1.001:
            ma_votes["buy"] += 1
        elif ltp < float(ma_val) * 0.999:
            ma_votes["sell"] += 1
        else:
            ma_votes["neutral"] += 1
    if int(st_dir.iloc[-1]) == 1:
        ma_votes["buy"] += 1
    else:
        ma_votes["sell"] += 1

    osc_votes = {"buy": 0, "neutral": 0, "sell": 0}
    rsi_v = float(rsi14.iloc[-1])
    if 42 <= rsi_v <= 68:
        osc_votes["buy"] += 1
    elif rsi_v > 72:
        osc_votes["sell"] += 1
    elif rsi_v < 30:
        osc_votes["buy"] += 1  # oversold bounce
    else:
        osc_votes["neutral"] += 1

    if float(macd_hist.iloc[-1]) > 0:
        osc_votes["buy"] += 1
    elif float(macd_hist.iloc[-1]) < 0:
        osc_votes["sell"] += 1
    else:
        osc_votes["neutral"] += 1

    sk = float(stoch_k.iloc[-1])
    if sk < 25:
        osc_votes["buy"] += 1
    elif sk > 80:
        osc_votes["sell"] += 1
    else:
        osc_votes["neutral"] += 1

    cci_v = float(cci20.iloc[-1])
    if cci_v < -100:
        osc_votes["buy"] += 1
    elif cci_v > 120:
        osc_votes["sell"] += 1
    else:
        osc_votes["neutral"] += 1

    mfi_v = float(mfi14.iloc[-1])
    if mfi_v < 30 or (45 <= mfi_v <= 70 and obv_slope_10 > 0):
        osc_votes["buy"] += 1
    elif mfi_v > 80:
        osc_votes["sell"] += 1
    else:
        osc_votes["neutral"] += 1

    if float(plus_di.iloc[-1]) > float(minus_di.iloc[-1]) and float(adx.iloc[-1]) >= 18:
        osc_votes["buy"] += 1
    elif float(minus_di.iloc[-1]) > float(plus_di.iloc[-1]) and float(adx.iloc[-1]) >= 18:
        osc_votes["sell"] += 1
    else:
        osc_votes["neutral"] += 1

    total_buy = ma_votes["buy"] + osc_votes["buy"]
    total_sell = ma_votes["sell"] + osc_votes["sell"]
    net_diff = total_buy - total_sell
    if net_diff >= 6:
        verdict = "STRONG_BUY"
    elif net_diff >= 2:
        verdict = "BUY"
    elif net_diff <= -6:
        verdict = "STRONG_SELL"
    elif net_diff <= -2:
        verdict = "SELL"
    else:
        verdict = "NEUTRAL"

    patterns = _detect_candlestick_patterns(data)

    # Chart series (tail bars)
    sub_idx = data.index[-tail:]
    series: List[Dict[str, Any]] = []
    for ts in sub_idx:
        series.append(
            {
                "date": ts.strftime("%Y-%m-%d"),
                "open": _safe_float(data.loc[ts, "open"]),
                "high": _safe_float(data.loc[ts, "high"]),
                "low": _safe_float(data.loc[ts, "low"]),
                "close": _safe_float(close.loc[ts]),
                "volume": int(volume.loc[ts]),
                "ema9": _safe_float(ema9.loc[ts]),
                "ema21": _safe_float(ema21.loc[ts]),
                "ema50": _safe_float(ema50.loc[ts]),
                "ema200": _safe_float(ema200.loc[ts]),
                "supertrend": _safe_float(supertrend.loc[ts]),
                "st_dir": int(st_dir.loc[ts]),
                "bb_upper": _safe_float(bb_upper.loc[ts]),
                "bb_lower": _safe_float(bb_lower.loc[ts]),
                "vwap": _safe_float(vwap_20.loc[ts]),
                "rsi": _safe_float(rsi14.loc[ts], 50.0, 1),
                "macd": _safe_float(macd.loc[ts], 0.0, 2),
                "macd_signal": _safe_float(macd_signal.loc[ts], 0.0, 2),
                "macd_hist": _safe_float(macd_hist.loc[ts], 0.0, 2),
                "stoch_k": _safe_float(stoch_k.loc[ts], 50.0, 1),
                "adx": _safe_float(adx.loc[ts], 20.0, 1),
            }
        )

    return {
        "symbol": symbol.upper(),
        "ltp": _safe_float(ltp),
        "verdict": verdict,
        "summary": {
            "moving_averages": ma_votes,
            "oscillators": osc_votes,
            "total_buy": total_buy,
            "total_neutral": ma_votes["neutral"] + osc_votes["neutral"],
            "total_sell": total_sell,
        },
        "latest": {
            "ema9": _safe_float(ema9.iloc[-1]),
            "ema21": _safe_float(ema21.iloc[-1]),
            "ema50": _safe_float(ema50.iloc[-1]),
            "ema200": _safe_float(ema200.iloc[-1]),
            "sma20": _safe_float(sma20.iloc[-1]),
            "sma50": _safe_float(sma50.iloc[-1]),
            "sma200": _safe_float(sma200.iloc[-1]),
            "supertrend": _safe_float(supertrend.iloc[-1]),
            "supertrend_dir": "BULL" if int(st_dir.iloc[-1]) == 1 else "BEAR",
            "adx_14": _safe_float(adx.iloc[-1], 20.0, 1),
            "plus_di": _safe_float(plus_di.iloc[-1], 20.0, 1),
            "minus_di": _safe_float(minus_di.iloc[-1], 20.0, 1),
            "tenkan": _safe_float(tenkan.iloc[-1]),
            "kijun": _safe_float(kijun.iloc[-1]),
            "senkou_a": _safe_float(senkou_a.iloc[-1]),
            "senkou_b": _safe_float(senkou_b.iloc[-1]),
            "ichimoku_bias": "BULLISH" if ltp > max(float(senkou_a.iloc[-1]), float(senkou_b.iloc[-1])) else ("BEARISH" if ltp < min(float(senkou_a.iloc[-1]), float(senkou_b.iloc[-1])) else "IN_CLOUD"),
            "rsi_14": _safe_float(rsi14.iloc[-1], 50.0, 1),
            "macd": _safe_float(macd.iloc[-1]),
            "macd_signal": _safe_float(macd_signal.iloc[-1]),
            "macd_hist": _safe_float(macd_hist.iloc[-1]),
            "stoch_k": _safe_float(stoch_k.iloc[-1], 50.0, 1),
            "stoch_d": _safe_float(stoch_d.iloc[-1], 50.0, 1),
            "cci_20": _safe_float(cci20.iloc[-1], 0.0, 1),
            "williams_r": _safe_float(williams_r.iloc[-1], -50.0, 1),
            "roc_10": _safe_float(roc10.iloc[-1], 0.0, 2),
            "mfi_14": _safe_float(mfi14.iloc[-1], 50.0, 1),
            "atr_14": _safe_float(atr14.iloc[-1]),
            "atr_pct": _safe_float((float(atr14.iloc[-1]) / max(ltp, 1e-9)) * 100.0, 1.5, 2),
            "bb_upper": _safe_float(bb_upper.iloc[-1]),
            "bb_lower": _safe_float(bb_lower.iloc[-1]),
            "bb_width_pct": _safe_float(bb_width_pct.iloc[-1], 0.0, 2),
            "bb_pct_b": _safe_float(bb_pct_b.iloc[-1], 50.0, 1),
            "squeeze_on": squeeze_on,
            "vwap_20": _safe_float(vwap_20.iloc[-1]),
            "obv_trend": "ACCUMULATION" if obv_slope_10 > 0 else "DISTRIBUTION",
            "rvol": _safe_float(rvol, 1.0, 2),
        },
        "pivots": pivots,
        "support_resistance": sr,
        "patterns": patterns,
        "series": series,
    }


def simulate_market_depth(symbol: str, ltp: float, base_volume: int = 500_000) -> Dict[str, Any]:
    """Generate a realistic 5-level NSE indicative bid/ask order-book ladder around LTP."""
    tick = 0.05 if ltp < 2500 else 0.10
    rng = np.random.default_rng(abs(hash(symbol)) % (2**31 - 1) + int(ltp * 100))
    scale = max(int(base_volume / 1800), 25)

    bids = []
    asks = []
    total_bid = 0
    total_ask = 0
    for lvl in range(1, 6):
        b_px = round(ltp - lvl * tick, 2)
        a_px = round(ltp + lvl * tick, 2)
        b_qty = int(rng.integers(scale // 2, scale * 3))
        a_qty = int(rng.integers(scale // 2, scale * 3))
        total_bid += b_qty
        total_ask += a_qty
        bids.append({"level": lvl, "price": b_px, "qty": b_qty, "orders": int(rng.integers(2, 24))})
        asks.append({"level": lvl, "price": a_px, "qty": a_qty, "orders": int(rng.integers(2, 24))})

    imbalance = round(((total_bid - total_ask) / max(total_bid + total_ask, 1)) * 100.0, 1)
    return {
        "symbol": symbol.upper(),
        "ltp": round(ltp, 2),
        "spread": round(asks[0]["price"] - bids[0]["price"], 2),
        "total_bid_qty": total_bid,
        "total_ask_qty": total_ask,
        "imbalance_pct": imbalance,
        "pressure": "BUYERS" if imbalance > 8 else ("SELLERS" if imbalance < -8 else "BALANCED"),
        "bids": bids,
        "asks": asks,
    }
