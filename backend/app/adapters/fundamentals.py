"""Free fundamental metrics, earnings-date gap risk filter (Gate 8), and India macro calendar."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.universe import UNIVERSE_BY_SYMBOL

logger = logging.getLogger(__name__)


class FundamentalsProvider:
    """Fetches free P/E, P/B, ROE, Debt/Equity, Dividend Yield & Next Earnings Date via yfinance.

    Results are cached for 24 hours in memory to keep the terminal snappy and avoid rate limits.
    """

    def __init__(self, ttl_seconds: int = 86_400) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: Dict[str, tuple[float, Dict[str, Any]]] = {}

    def get_fundamentals(self, symbol: str, allow_network: bool = True) -> Dict[str, Any]:
        sym = symbol.upper()
        spec = UNIVERSE_BY_SYMBOL.get(sym)
        if not spec:
            return {"symbol": sym, "available": False, "earnings_safe": True}

        cached = self._cache.get(sym)
        if cached and (time.time() - cached[0]) < self.ttl_seconds:
            return cached[1]

        # ETFs / Gold / Silver / Bonds don't have corporate earnings
        if spec.is_hedge or spec.is_benchmark or spec.segment.value in ("ETF", "BOND", "COMM"):
            data = {
                "symbol": sym,
                "available": False,
                "is_etf_or_index": True,
                "pe_ratio": None,
                "pb_ratio": None,
                "roe_pct": None,
                "debt_to_equity": None,
                "dividend_yield_pct": None,
                "market_cap_cr": None,
                "next_earnings_date": None,
                "earnings_days_away": None,
                "earnings_safe": True,
                "note": "ETF / Index / Commodity — no corporate earnings gap risk.",
            }
            self._cache[sym] = (time.time(), data)
            return data

        if not allow_network:
            return {
                "symbol": sym,
                "available": False,
                "earnings_safe": True,
                "earnings_days_away": None,
                "pe_ratio": None,
                "roe_pct": None,
                "note": "Cached fundamentals pending background refresh.",
            }

        try:
            import yfinance as yf
            ticker = yf.Ticker(spec.yahoo_symbol)
            info = ticker.info or {}

            next_earn_str: Optional[str] = None
            days_away: Optional[int] = None
            try:
                cal = ticker.calendar
                if isinstance(cal, dict) and cal.get("Earnings Date"):
                    ed_list = cal["Earnings Date"]
                    if isinstance(ed_list, list) and ed_list:
                        first = ed_list[0]
                        ed_date = first.date() if isinstance(first, datetime) else first
                        if isinstance(ed_date, date):
                            next_earn_str = ed_date.isoformat()
                            days_away = (ed_date - datetime.now(timezone.utc).date()).days
            except Exception:
                pass

            mcap = info.get("marketCap")
            roe = info.get("returnOnEquity")
            div_y = info.get("dividendYield")
            pe = info.get("trailingPE")
            pb = info.get("priceToBook")
            dte = info.get("debtToEquity")

            earnings_safe = True if (days_away is None or days_away < 0 or days_away > 7) else False

            data = {
                "symbol": sym,
                "available": bool(pe or pb or roe or mcap),
                "is_etf_or_index": False,
                "pe_ratio": round(float(pe), 2) if isinstance(pe, (int, float)) else None,
                "pb_ratio": round(float(pb), 2) if isinstance(pb, (int, float)) else None,
                "roe_pct": round(float(roe) * 100.0, 2) if isinstance(roe, (int, float)) else None,
                "debt_to_equity": round(float(dte), 1) if isinstance(dte, (int, float)) else None,
                "dividend_yield_pct": round(float(div_y) * 100.0, 2) if isinstance(div_y, (int, float)) and div_y < 1 else (round(float(div_y), 2) if isinstance(div_y, (int, float)) else None),
                "market_cap_cr": round(float(mcap) / 1e7, 0) if isinstance(mcap, (int, float)) else None,
                "next_earnings_date": next_earn_str,
                "earnings_days_away": days_away,
                "earnings_safe": earnings_safe,
                "note": (
                    f"CAUTION: Earnings in {days_away} day(s) ({next_earn_str}) — gap risk elevated!"
                    if not earnings_safe
                    else ("Earnings window clear (>7 days)." if next_earn_str else "No imminent earnings date found.")
                ),
            }
            self._cache[sym] = (time.time(), data)
            return data
        except Exception as exc:
            logger.debug("Fundamentals fetch failed for %s: %s", sym, exc)
            return {
                "symbol": sym,
                "available": False,
                "earnings_safe": True,
                "earnings_days_away": None,
                "pe_ratio": None,
                "roe_pct": None,
                "note": "Offline / rate-limited — fundamentals unavailable.",
            }

    def get_macro_events(self) -> List[Dict[str, str]]:
        """Return recurring high-impact Indian market event reminders for risk management."""
        today = datetime.now(timezone.utc).date()
        # Next Thursday weekly expiry heuristic (NSE index weekly expiry awareness)
        days_to_thu = (3 - today.weekday()) % 7
        next_expiry = today.toordinal() + days_to_thu
        exp_date = date.fromordinal(next_expiry)
        return [
            {
                "event": "NSE Weekly Index Expiry",
                "date": exp_date.isoformat(),
                "days_away": str(days_to_thu),
                "impact": "HIGH",
                "guidance": "Expect elevated gamma/theta swings after 13:30 IST. Avoid oversized naked options.",
            },
            {
                "event": "RBI Monetary Policy (Bi-Monthly MPC)",
                "date": "Watch Feb / Apr / Jun / Aug / Oct / Dec",
                "days_away": "—",
                "impact": "HIGH",
                "guidance": "Tighten stop-losses on BANKNIFTY, Financials & Auto prior to 10:00 IST policy release.",
            },
            {
                "event": "Quarterly Earnings Season",
                "date": "Jan / Apr / Jul / Oct",
                "days_away": "—",
                "impact": "MEDIUM",
                "guidance": "Gate 8 automatically warns when a stock reports results within 7 days.",
            },
        ]
