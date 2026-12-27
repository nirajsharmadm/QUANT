"""Live Indian broker adapter stubs showing clean plug-in points for Phase 2 live trading."""

from __future__ import annotations

import os
from typing import Dict, List


SUPPORTED_BROKERS: List[Dict[str, str]] = [
    {
        "id": "paper",
        "name": "QUANT Paper Engine",
        "status": "ACTIVE",
        "cost": "Free",
        "env_vars": "None required",
        "notes": "Full Indian STT/GST/stamp-duty simulation with semi-automated 1-click confirmation.",
    },
    {
        "id": "kite",
        "name": "Zerodha Kite Connect",
        "status": "READY_TO_CONNECT" if not os.getenv("KITE_API_KEY") else "CONFIGURED",
        "cost": "Paid API (₹2,000/mo)",
        "env_vars": "KITE_API_KEY, KITE_API_SECRET, KITE_ACCESS_TOKEN",
        "notes": "Industry-standard WebSocket tick stream & order execution for NSE/BSE/NFO/MCX.",
    },
    {
        "id": "dhan",
        "name": "DhanHQ API",
        "status": "READY_TO_CONNECT" if not os.getenv("DHAN_ACCESS_TOKEN") else "CONFIGURED",
        "cost": "Free Data/Trading API",
        "env_vars": "DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN",
        "notes": "Strong option-chain API, fast WebSockets, great for Index F&O.",
    },
    {
        "id": "angel",
        "name": "Angel One SmartAPI",
        "status": "READY_TO_CONNECT" if not os.getenv("ANGEL_API_KEY") else "CONFIGURED",
        "cost": "Free Trading API",
        "env_vars": "ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_TOTP_SECRET",
        "notes": "Supports SmartWebSocket v2, historical candles, and TOTP login.",
    },
    {
        "id": "upstox",
        "name": "Upstox API v2",
        "status": "READY_TO_CONNECT" if not os.getenv("UPSTOX_ACCESS_TOKEN") else "CONFIGURED",
        "cost": "Free API",
        "env_vars": "UPSTOX_API_KEY, UPSTOX_API_SECRET, UPSTOX_ACCESS_TOKEN",
        "notes": "Modern REST + Protobuf WebSocket feed for NSE/NFO/MCX.",
    },
    {
        "id": "fyers",
        "name": "Fyers API v3",
        "status": "READY_TO_CONNECT" if not os.getenv("FYERS_ACCESS_TOKEN") else "CONFIGURED",
        "cost": "Free API",
        "env_vars": "FYERS_APP_ID, FYERS_SECRET_KEY, FYERS_ACCESS_TOKEN",
        "notes": "Low-latency tick data and generous historical candle limits.",
    },
]
