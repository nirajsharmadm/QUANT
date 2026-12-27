"""Free Indian market data adapter with non-blocking live Yahoo Finance (NSE/VIX), intraday, and 5Y history."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from app.adapters.base import MarketDataAdapter
from app.core.market_hours import IST, get_indian_market_status
from app.core.models import Quote
from app.core.universe import UNIVERSE, UNIVERSE_BY_SYMBOL

logger = logging.getLogger(__name__)


class FreeIndianMarketDataAdapter(MarketDataAdapter):
    """Fetches real NSE/ETF/Gold/Silver/Index OHLCV & India VIX from Yahoo Finance via yfinance.

    Supports non-blocking background startup (async_init=True) so QUANT.exe opens in ~1 second
    while live NSE data downloads cleanly in the background. Falls back gracefully per-symbol to
    factor-correlated simulation when offline or rate-limited.
    """

    def __init__(self, provider: str = "auto", seed: int = 2026, async_init: bool = False) -> None:
        self.provider = provider
        self._rng = np.random.default_rng(seed)
        self._lock = threading.Lock()
        self.india_vix: float = 13.85
        self.vix_history: pd.Series = pd.Series(dtype=float)
        self.source_label: str = "calibrated_nse_sim"
        self.is_syncing: bool = False
        self.live_symbols: List[str] = []
        self.simulated_symbols: List[str] = []
        self.last_synced_ist: str | None = None
        self.last_bar_date: str | None = None
        self.last_error: str | None = None
        self.prices_df: pd.DataFrame = pd.DataFrame()
        self.ohlc_history: Dict[str, pd.DataFrame] = {}
        self.quotes: Dict[str, Quote] = {}
        self._long_history_cache: Dict[str, pd.DataFrame] = {}
        self._intraday_cache: Dict[str, tuple[float, List[Dict[str, Any]]]] = {}

        # Bootstrap immediately so every endpoint has full coherent data in < 50ms
        self._bootstrap_synthetic(days=260)

        if self.provider in ("auto", "yfinance"):
            if async_init:
                self.start_background_sync(period="1y")
            else:
                self.refresh_live_data(period="1y")

    def start_background_sync(self, period: str = "1y") -> None:
        if self.is_syncing:
            return
        t = threading.Thread(target=self.refresh_live_data, kwargs={"period": period}, daemon=True)
        t.start()

    def _bootstrap_synthetic(self, days: int = 260) -> None:
        dates: List[pd.Timestamp] = []
        cursor = datetime.now(timezone.utc).date()
        while len(dates) < days:
            if cursor.weekday() < 5:
                dates.append(pd.Timestamp(cursor))
            cursor -= timedelta(days=1)
        dates.reverse()

        n = len(dates)
        mkt_shocks = self._rng.normal(0.0, 1.0, n)
        regime_wave = 0.0005 * np.sin(np.linspace(0, 3.2 * np.pi, n))
        rate_shocks = self._rng.normal(0.0, 1.0, n)
        it_shocks = self._rng.normal(0.0, 1.0, n)
        fin_shocks = self._rng.normal(0.0, 1.0, n)
        gold_shocks = self._rng.normal(0.0, 1.0, n)

        close_map: Dict[str, np.ndarray] = {}
        for spec in UNIVERSE:
            sigma_d = spec.annual_vol_prior / np.sqrt(252.0)
            mu_d = spec.annual_drift_prior / 252.0
            idio = self._rng.normal(0.0, 1.0, n)

            if spec.symbol == "LIQUIDBEES":
                rets = np.full(n, mu_d) + idio * (sigma_d * 0.4)
            elif spec.symbol in ("GOLDBEES", "SILVERBEES"):
                rets = mu_d + sigma_d * (-0.18 * mkt_shocks + 0.25 * rate_shocks + 0.90 * gold_shocks)
            else:
                sec_shock = 0.0
                if spec.sector == "IT":
                    sec_shock = 0.42 * it_shocks
                elif spec.sector == "Financials":
                    sec_shock = 0.48 * fin_shocks
                elif spec.sector in ("Auto", "Industrials"):
                    sec_shock = 0.20 * fin_shocks - 0.12 * rate_shocks

                beta_component = 0.62 * spec.beta_prior * (mkt_shocks * 0.0092)
                idio_component = idio * (sigma_d * 0.65) + sec_shock * (sigma_d * 0.55)
                rets = mu_d + regime_wave + beta_component + idio_component

            rets = np.clip(rets, -0.09, 0.09)
            raw_path = np.exp(np.cumsum(rets))
            scale = spec.base_price / raw_path[-1]
            closes = np.round(raw_path * scale, 2)
            close_map[spec.symbol] = closes

            opens = np.round(closes * (1.0 + self._rng.normal(0.0, 0.0025, n)), 2)
            highs = np.round(np.maximum(opens, closes) * (1.0 + np.abs(self._rng.normal(0.0, 0.0055, n))), 2)
            lows = np.round(np.minimum(opens, closes) * (1.0 - np.abs(self._rng.normal(0.0, 0.0055, n))), 2)
            vols = self._rng.integers(300_000, 6_500_000, n)
            self.ohlc_history[spec.symbol] = pd.DataFrame(
                {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
                index=dates,
            )

            prev_c = float(closes[-2])
            ltp = float(closes[-1])
            chg = round(ltp - prev_c, 2)
            self.quotes[spec.symbol] = Quote(
                symbol=spec.symbol,
                ltp=ltp,
                prev_close=prev_c,
                open=float(opens[-1]),
                high=float(highs[-1]),
                low=float(lows[-1]),
                volume=int(vols[-1]),
                change=chg,
                change_pct=round((chg / max(prev_c, 1e-9)) * 100.0, 2),
                source="calibrated_nse_sim",
            )

        self.prices_df = pd.DataFrame(close_map, index=dates)
        # Seed synthetic India VIX history so IV Rank / Percentile work immediately
        vix_walk = np.clip(14.0 + np.cumsum(self._rng.normal(0.0, 0.35, n)), 10.5, 28.0)
        self.vix_history = pd.Series(np.round(vix_walk, 2), index=dates)
        self.india_vix = float(self.vix_history.iloc[-1])
        self.live_symbols = []
        self.simulated_symbols = [s.symbol for s in UNIVERSE]
        self.last_bar_date = dates[-1].strftime("%Y-%m-%d")

    def refresh_live_data(self, period: str = "1y") -> Dict[str, Any]:
        """Batch-download real NSE/Index/ETF/India VIX data from Yahoo Finance via yfinance."""
        if not self._lock.acquire(blocking=False):
            return self.get_status()
        self.is_syncing = True
        try:
            try:
                import yfinance as yf
            except Exception as exc:
                self.last_error = f"yfinance unavailable: {exc}"
                self.source_label = "calibrated_nse_sim"
                return self.get_status()

            ticker_map = {spec.symbol: spec.yahoo_symbol for spec in UNIVERSE}
            all_tickers = list(ticker_map.values()) + ["^INDIAVIX"]
            try:
                raw = yf.download(
                    tickers=all_tickers,
                    period=period,
                    interval="1d",
                    group_by="ticker",
                    auto_adjust=True,
                    progress=False,
                    threads=True,
                )
            except Exception as exc:
                logger.warning("yfinance batch download failed: %s", exc)
                self.last_error = str(exc)[:200]
                self.source_label = "calibrated_nse_sim"
                return self.get_status()

            if raw is None or len(raw) == 0:
                self.last_error = "Empty response from Yahoo Finance"
                self.source_label = "calibrated_nse_sim"
                return self.get_status()

            # Extract India VIX history for real IV Rank & IV Percentile
            try:
                if isinstance(raw.columns, pd.MultiIndex) and "^INDIAVIX" in raw.columns.get_level_values(0):
                    vix_s = raw["^INDIAVIX"]["Close"].dropna()
                    if len(vix_s) > 0:
                        idx_v = pd.to_datetime(vix_s.index).tz_localize(None).normalize()
                        self.vix_history = pd.Series(vix_s.astype(float).to_numpy(), index=idx_v)
                        self.vix_history = self.vix_history[~self.vix_history.index.duplicated(keep="last")].sort_index()
                        self.india_vix = round(float(self.vix_history.iloc[-1]), 2)
            except Exception:
                pass

            live_syms: List[str] = []
            sim_syms: List[str] = []
            live_closes: Dict[str, pd.Series] = {}

            for spec in UNIVERSE:
                yt = spec.yahoo_symbol
                try:
                    if isinstance(raw.columns, pd.MultiIndex):
                        if yt not in raw.columns.get_level_values(0):
                            sim_syms.append(spec.symbol)
                            continue
                        sub = raw[yt].dropna(subset=["Close"])
                    else:
                        sub = raw.dropna(subset=["Close"])

                    if len(sub) < 40:
                        sim_syms.append(spec.symbol)
                        continue

                    idx = pd.to_datetime(sub.index).tz_localize(None).normalize()
                    df = pd.DataFrame(
                        {
                            "open": sub["Open"].astype(float).to_numpy(),
                            "high": sub["High"].astype(float).to_numpy(),
                            "low": sub["Low"].astype(float).to_numpy(),
                            "close": sub["Close"].astype(float).to_numpy(),
                            "volume": sub["Volume"].fillna(0).astype(int).to_numpy(),
                        },
                        index=idx,
                    )
                    df = df[~df.index.duplicated(keep="last")].sort_index()
                    self.ohlc_history[spec.symbol] = df
                    live_closes[spec.symbol] = df["close"]

                    ltp = round(float(df["close"].iloc[-1]), 2)
                    prev_c = round(float(df["close"].iloc[-2]), 2) if len(df) >= 2 else ltp
                    chg = round(ltp - prev_c, 2)
                    self.quotes[spec.symbol] = Quote(
                        symbol=spec.symbol,
                        ltp=ltp,
                        prev_close=prev_c,
                        open=round(float(df["open"].iloc[-1]), 2),
                        high=round(float(df["high"].iloc[-1]), 2),
                        low=round(float(df["low"].iloc[-1]), 2),
                        volume=int(df["volume"].iloc[-1]),
                        change=chg,
                        change_pct=round((chg / max(prev_c, 1e-9)) * 100.0, 2),
                        source="yfinance_live",
                    )
                    live_syms.append(spec.symbol)
                except Exception as exc:
                    logger.debug("Fallback for %s (%s): %s", spec.symbol, yt, exc)
                    sim_syms.append(spec.symbol)

            if live_closes:
                live_df = pd.DataFrame(live_closes).sort_index().ffill().bfill()
                for s in sim_syms:
                    if s in self.prices_df.columns:
                        aligned = self.prices_df[s].reindex(live_df.index, method="nearest")
                        live_df[s] = aligned.to_numpy()
                ordered_cols = [spec.symbol for spec in UNIVERSE if spec.symbol in live_df.columns]
                self.prices_df = live_df[ordered_cols]
                self.last_bar_date = self.prices_df.index[-1].strftime("%Y-%m-%d")

            self.live_symbols = live_syms
            self.simulated_symbols = sim_syms
            self.last_synced_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

            if len(live_syms) == len(UNIVERSE):
                self.source_label = "yfinance_live"
                self.last_error = None
            elif len(live_syms) > 0:
                self.source_label = "yfinance_partial"
                self.last_error = None
            else:
                self.source_label = "calibrated_nse_sim"

            return self.get_status()
        finally:
            self.is_syncing = False
            self._lock.release()

    def get_iv_metrics(self) -> Dict[str, float]:
        """Compute India VIX IV Rank & IV Percentile over trailing 1-year history."""
        if len(self.vix_history) < 20:
            return {"india_vix": self.india_vix, "iv_rank": 50.0, "iv_percentile": 50.0, "vix_52w_low": 10.5, "vix_52w_high": 24.0}
        v = self.vix_history.tail(252)
        cur = float(self.india_vix)
        lo = float(v.min())
        hi = float(v.max())
        iv_rank = ((cur - lo) / max(hi - lo, 0.1)) * 100.0
        iv_pct = float((v <= cur).mean() * 100.0)
        return {
            "india_vix": round(cur, 2),
            "iv_rank": round(float(np.clip(iv_rank, 0.0, 100.0)), 1),
            "iv_percentile": round(float(np.clip(iv_pct, 0.0, 100.0)), 1),
            "vix_52w_low": round(lo, 2),
            "vix_52w_high": round(hi, 2),
        }

    def fetch_intraday_ohlc(self, symbol: str, interval: str = "15m", period: str = "5d") -> Dict[str, Any]:
        """Fetch free intraday bars (5m/15m/60m) from yfinance with 5-minute memory cache."""
        sym = symbol.upper()
        spec = UNIVERSE_BY_SYMBOL.get(sym)
        if not spec:
            return {"symbol": sym, "interval": interval, "source": "unknown", "bars": []}
        cache_key = f"{sym}:{interval}"
        import time as _t
        cached = self._intraday_cache.get(cache_key)
        if cached and (_t.time() - cached[0]) < 300:
            return {"symbol": sym, "interval": interval, "source": "yfinance_intraday_cache", "bars": cached[1]}

        if self.provider in ("auto", "yfinance"):
            try:
                import yfinance as yf
                df = yf.Ticker(spec.yahoo_symbol).history(period=period, interval=interval, auto_adjust=True)
                if df is not None and len(df) >= 10:
                    bars = [
                        {
                            "date": idx.strftime("%Y-%m-%d %H:%M"),
                            "open": round(float(r["Open"]), 2),
                            "high": round(float(r["High"]), 2),
                            "low": round(float(r["Low"]), 2),
                            "close": round(float(r["Close"]), 2),
                            "volume": int(r["Volume"] or 0),
                        }
                        for idx, r in df.tail(100).iterrows()
                    ]
                    self._intraday_cache[cache_key] = (_t.time(), bars)
                    return {"symbol": sym, "interval": interval, "source": "yfinance_intraday", "bars": bars}
            except Exception as exc:
                logger.debug("Intraday fetch failed for %s: %s", sym, exc)

        # Fallback to latest daily OHLC tail
        fallback = self.get_ohlc(sym, tail=60)
        return {"symbol": sym, "interval": "1d_fallback", "source": "daily_fallback", "bars": fallback}

    def fetch_long_history(self, symbol: str, period: str = "3y") -> pd.DataFrame:
        """Fetch 3Y–5Y daily OHLCV history for out-of-sample 7-Gate backtesting (cached)."""
        sym = symbol.upper()
        cache_key = f"{sym}:{period}"
        if cache_key in self._long_history_cache:
            return self._long_history_cache[cache_key].copy()

        spec = UNIVERSE_BY_SYMBOL.get(sym)
        if spec and self.provider in ("auto", "yfinance"):
            try:
                import yfinance as yf
                df = yf.Ticker(spec.yahoo_symbol).history(period=period, interval="1d", auto_adjust=True)
                if df is not None and len(df) >= 120:
                    idx = pd.to_datetime(df.index).tz_localize(None).normalize()
                    out = pd.DataFrame(
                        {
                            "open": df["Open"].astype(float).to_numpy(),
                            "high": df["High"].astype(float).to_numpy(),
                            "low": df["Low"].astype(float).to_numpy(),
                            "close": df["Close"].astype(float).to_numpy(),
                            "volume": df["Volume"].fillna(0).astype(int).to_numpy(),
                        },
                        index=idx,
                    )
                    out = out[~out.index.duplicated(keep="last")].sort_index()
                    self._long_history_cache[cache_key] = out
                    return out.copy()
            except Exception as exc:
                logger.debug("Long history fetch failed for %s: %s", sym, exc)

        return self.ohlc_history.get(sym, pd.DataFrame()).copy()

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "source_label": self.source_label,
            "is_syncing": self.is_syncing,
            "live_count": len(self.live_symbols),
            "simulated_count": len(self.simulated_symbols),
            "total_symbols": len(UNIVERSE),
            "live_symbols": self.live_symbols,
            "simulated_symbols": self.simulated_symbols,
            "india_vix": self.india_vix,
            "iv_metrics": self.get_iv_metrics(),
            "last_synced_ist": self.last_synced_ist,
            "last_bar_date": self.last_bar_date,
            "last_error": self.last_error,
            "market_session": get_indian_market_status(),
        }

    def get_history(self, symbols: List[str], days: int = 260) -> pd.DataFrame:
        cols = [s for s in symbols if s in self.prices_df.columns]
        return self.prices_df[cols].tail(days).copy()

    def get_returns(self) -> pd.DataFrame:
        return self.prices_df.pct_change().dropna()

    def get_quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        return {s: self.quotes[s] for s in symbols if s in self.quotes}

    def step_live_tick(self) -> Dict[str, Quote]:
        market = get_indian_market_status()
        if not market["is_open"] and self.source_label in ("yfinance_live", "yfinance_partial"):
            return dict(self.quotes)

        common_shock = float(self._rng.normal(0.0, 0.00055))
        now_iso = datetime.now(timezone.utc).isoformat()
        self.india_vix = round(
            float(np.clip(self.india_vix - common_shock * 90.0 + self._rng.normal(0.0, 0.05), 10.2, 34.0)), 2
        )

        for spec in UNIVERSE:
            q = self.quotes[spec.symbol]
            if spec.symbol == "LIQUIDBEES":
                pct = float(self._rng.normal(0.00001, 0.00002))
            elif spec.symbol in ("GOLDBEES", "SILVERBEES"):
                pct = float(-0.15 * common_shock + self._rng.normal(0.0, 0.00035))
            else:
                pct = float(spec.beta_prior * common_shock + self._rng.normal(0.0, 0.00065))

            new_ltp = round(max(q.prev_close * 0.85, q.ltp * (1.0 + pct)), 2)
            chg = round(new_ltp - q.prev_close, 2)
            new_q = Quote(
                symbol=spec.symbol,
                ltp=new_ltp,
                prev_close=q.prev_close,
                open=q.open,
                high=max(q.high, new_ltp),
                low=min(q.low, new_ltp),
                volume=q.volume + int(self._rng.integers(500, 14_000)),
                change=chg,
                change_pct=round((chg / max(q.prev_close, 1e-9)) * 100.0, 2),
                timestamp=now_iso,
                source=q.source,
            )
            self.quotes[spec.symbol] = new_q
            self.prices_df.iloc[-1, self.prices_df.columns.get_loc(spec.symbol)] = new_ltp

        return dict(self.quotes)

    def get_ohlc(self, symbol: str, tail: int = 90) -> List[Dict[str, object]]:
        df = self.ohlc_history.get(symbol)
        if df is None:
            return []
        sub = df.tail(tail)
        return [
            {
                "date": idx.strftime("%Y-%m-%d"),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": int(row["volume"]),
            }
            for idx, row in sub.iterrows()
        ]
