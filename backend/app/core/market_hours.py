"""Indian (NSE/BSE) & Global (US NYSE/NASDAQ) market session helper."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Dict

IST = timezone(timedelta(hours=5, minutes=30))
EST = timezone(timedelta(hours=-5))

NSE_PREOPEN_START = time(9, 0)
NSE_OPEN = time(9, 15)
NSE_CLOSE = time(15, 30)

US_OPEN = time(9, 30)
US_CLOSE = time(16, 0)


def get_indian_market_status(now_utc: datetime | None = None) -> Dict[str, object]:
    """Return current NSE market session status in IST."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    weekday = now.weekday()
    t = now.time()

    if weekday >= 5:
        status = "CLOSED_WEEKEND"
        label = "Weekend Closed"
        is_open = False
    elif NSE_PREOPEN_START <= t < NSE_OPEN:
        status = "PRE_OPEN"
        label = "Pre-Open Session"
        is_open = False
    elif NSE_OPEN <= t <= NSE_CLOSE:
        status = "OPEN"
        label = "NSE Market Open"
        is_open = True
    else:
        status = "CLOSED_AFTER_HOURS"
        label = "After Hours"
        is_open = False

    return {
        "market": "IN",
        "exchange": "NSE",
        "currency": "INR",
        "status": status,
        "label": label,
        "is_open": is_open,
        "ist_time": now.strftime("%Y-%m-%d %H:%M:%S IST"),
        "weekday": now.strftime("%A"),
    }


def get_us_market_status(now_utc: datetime | None = None) -> Dict[str, object]:
    """Return approximate NYSE/NASDAQ session status (EST baseline)."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(EST)
    weekday = now.weekday()
    t = now.time()
    if weekday >= 5:
        status, label, is_open = "CLOSED_WEEKEND", "US Weekend Closed", False
    elif US_OPEN <= t <= US_CLOSE:
        status, label, is_open = "OPEN", "NYSE/NASDAQ Open", True
    else:
        status, label, is_open = "CLOSED_AFTER_HOURS", "US After Hours", False
    return {
        "market": "US",
        "exchange": "NYSE/NASDAQ",
        "currency": "USD",
        "status": status,
        "label": label,
        "is_open": is_open,
        "local_time": now.strftime("%Y-%m-%d %H:%M:%S EST"),
        "weekday": now.strftime("%A"),
    }
