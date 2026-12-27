"""Free Indian market data adapter with live Yahoo Finance (NSE/BSE/VIX) and calibrated fallback."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import logging
import numpy as np
import pandas as pd

from app.adapters.base import MarketDataAdapter
from app.core.market_hours import IST, get_indian_market_status
from app.core.models import Quote
from app.core.universe import UNIVERSE

logger = logging.getLogger(__name__)


class FreeIndianMarketDataAdapter(MarketDataAdapter):
    """Fetches real NSE/ETF/Gold/Index OHLCV histories & quotes from Yahoo Finance via yfinance.

    Falls back gracefully (per-symbol or globally) to a factor-correlated simulation calibrated
    to Indian equity vols, betas, and sector correlations when offline, rate-limited, or when
    provider='synthetic' (e.g., deterministic unit tests).
    """

    def __init__(self, provider: str = "auto", seed: int = 2026) -> None:
        self.provider = provider
        self._rng = np.random.default_rng(seed)
        self.india_vix: float = 13.85
        self.source_label: str = "calibrated_nse_sim"
        self.live_symbols: List[str] = []
        self.simulated_symbols: List[str] = []
        self.last_synced_ist: str | None = None
        self.last_bar_date: str | None = None
        self.last_error: str | None = None
        self.prices_df: pd.DataFrame = pd.DataFrame()
        self.ohlc_history: Dict[str, pd.DataFrame] = {}
        self.quotes: Dict[str, Quote] = {}

        # Always bootstrap calibrated fallback first so every symbol has clean complete history
        self._bootstrap_synthetic(days=260)

        if self.provider in ("auto", "yfinance"):
            self.refresh_live_data(period="1y")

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
            elif spec.symbol == "GOLDBEES":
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
        self.live_symbols = []
        self.simulated_symbols = [s.symbol for s in UNIVERSE]
        self.last_bar_date = dates[-1].strftime("%Y-%m-%d")

    def refresh_live_data(self, period: str = "1y") -> Dict[str, Any]:
        """Batch-download real NSE/Index/ETF/India VIX data from Yahoo Finance via yfinance."""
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

        # Extract India VIX if present
        try:
            if isinstance(raw.columns, pd.MultiIndex) and "^INDIAVIX" in raw.columns.get_level_values(0):
                vix_s = raw["^INDIAVIX"]["Close"].dropna()
                if len(vix_s) > 0:
                    self.india_vix = round(float(vix_s.iloc[-1]), 2)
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

                # Normalize timezone-naive daily index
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
            # Keep any simulated fallback symbols aligned to the live date index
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

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "source_label": self.source_label,
            "live_count": len(self.live_symbols),
            "simulated_count": len(self.simulated_symbols),
            "total_symbols": len(UNIVERSE),
            "live_symbols": self.live_symbols,
            "simulated_symbols": self.simulated_symbols,
            "india_vix": self.india_vix,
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
        """Advance quotes by one realistic market micro-tick around the latest anchor price.

        When the NSE market is closed (weekend/after-hours) and real yfinance quotes are loaded,
        keep real closing prices stable without drifting away from reality.
        """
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
            elif spec.symbol == "GOLDBEES":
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
