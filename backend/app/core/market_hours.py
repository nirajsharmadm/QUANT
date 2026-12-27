"""Indian equity & F&O market session helper (NSE/BSE, IST UTC+05:30)."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Dict

IST = timezone(timedelta(hours=5, minutes=30))

NSE_PREOPEN_START = time(9, 0)
NSE_OPEN = time(9, 15)
NSE_CLOSE = time(15, 30)


def get_indian_market_status(now_utc: datetime | None = None) -> Dict[str, object]:
    """Return current NSE market session status in IST."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    weekday = now.weekday()  # 0=Mon .. 6=Sun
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
        "exchange": "NSE",
        "status": status,
        "label": label,
        "is_open": is_open,
        "ist_time": now.strftime("%Y-%m-%d %H:%M:%S IST"),
        "weekday": now.strftime("%A"),
    }
