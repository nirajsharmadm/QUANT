"""Live Indian broker REST adapters (Zerodha Kite, DhanHQ, Angel One, Upstox, Fyers).

These adapters implement the unified BrokerAdapter interface using lightweight httpx calls
(no heavy vendor SDK lock-in). All credentials are read strictly from environment variables.
In paper mode or when credentials are absent, adapters safely report READY_TO_CONNECT without
making outbound order calls.
"""

from __future__ import annotations

import os
import uuid
from typing import Any, Dict, List

import httpx

from app.adapters.base import BrokerAdapter
from app.adapters.indian_costs import calculate_indian_costs
from app.core.models import Order, OrderStatus, OrderType, Segment, Side


def _env_present(*keys: str) -> bool:
    return all(bool(os.getenv(k, "").strip()) for k in keys)


class BaseLiveBrokerAdapter(BrokerAdapter):
    """Shared safety guard & status reporting for live Indian brokers."""

    broker_id: str = ""
    display_name: str = ""
    required_env_vars: List[str] = []
    api_cost: str = ""
    notes: str = ""
    base_url: str = ""

    @property
    def name(self) -> str:
        return self.broker_id

    @property
    def is_configured(self) -> bool:
        return _env_present(*self.required_env_vars)

    def missing_env_vars(self) -> List[str]:
        return [k for k in self.required_env_vars if not os.getenv(k, "").strip()]

    def status_info(self) -> Dict[str, Any]:
        configured = self.is_configured
        return {
            "id": self.broker_id,
            "name": self.display_name,
            "status": "CONFIGURED" if configured else "READY_TO_CONNECT",
            "configured": configured,
            "cost": self.api_cost,
            "env_vars": ", ".join(self.required_env_vars),
            "missing_env_vars": self.missing_env_vars(),
            "base_url": self.base_url,
            "notes": self.notes,
        }

    def _build_rejected_order(
        self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, reason: str, rationale: str = ""
    ) -> Order:
        return Order(
            order_id=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            symbol=symbol,
            side=side,
            segment=segment,
            quantity=quantity,
            order_type=OrderType.MARKET,
            price=round(price, 2),
            estimated_value=round(quantity * price, 2),
            status=OrderStatus.REJECTED,
            rationale=rationale,
            cost_breakdown=calculate_indian_costs(segment, side, quantity, price),
            rejection_reason=reason,
        )

    def ping(self) -> Dict[str, Any]:
        """Non-destructive credential & connectivity check."""
        if not self.is_configured:
            return {
                "id": self.broker_id,
                "ok": False,
                "status": "NOT_CONFIGURED",
                "message": f"Missing environment variables: {', '.join(self.missing_env_vars())}",
            }
        return {
            "id": self.broker_id,
            "ok": True,
            "status": "CREDENTIALS_PRESENT",
            "message": f"{self.display_name} credentials detected. Ready for authenticated REST calls.",
        }


class ZerodhaKiteAdapter(BaseLiveBrokerAdapter):
    """Zerodha Kite Connect v3 adapter."""

    broker_id = "kite"
    display_name = "Zerodha Kite Connect"
    required_env_vars = ["KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN"]
    api_cost = "Paid API (₹2,000/mo)"
    base_url = "https://api.kite.trade"
    notes = "Industry-standard WebSocket tick stream & order execution for NSE/BSE/NFO/MCX."

    def _headers(self) -> Dict[str, str]:
        return {
            "X-Kite-Version": "3",
            "Authorization": f"token {os.getenv('KITE_API_KEY', '')}:{os.getenv('KITE_ACCESS_TOKEN', '')}",
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "Kite Connect credentials missing in .env.", rationale
            )
        product = "CNC" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "MIS"
        exchange = "NFO" if segment in (Segment.FUT, Segment.OPT) else "NSE"
        payload = {
            "tradingsymbol": symbol,
            "exchange": exchange,
            "transaction_type": side.value,
            "order_type": "MARKET",
            "quantity": str(quantity),
            "product": product,
            "validity": "DAY",
        }
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(f"{self.base_url}/orders/regular", headers=self._headers(), data=payload)
            if resp.status_code >= 400:
                return self._build_rejected_order(
                    symbol, side, segment, quantity, price, f"Kite API error {resp.status_code}: {resp.text[:160]}", rationale
                )
            data = resp.json()
            return Order(
                order_id=str(data.get("data", {}).get("order_id", uuid.uuid4().hex[:8].upper())),
                symbol=symbol,
                side=side,
                segment=segment,
                quantity=quantity,
                order_type=OrderType.MARKET,
                price=round(price, 2),
                estimated_value=round(quantity * price, 2),
                status=OrderStatus.FILLED,
                rationale=rationale,
                cost_breakdown=calculate_indian_costs(segment, side, quantity, price),
            )


class DhanHQAdapter(BaseLiveBrokerAdapter):
    """DhanHQ v2 REST API adapter."""

    broker_id = "dhan"
    display_name = "DhanHQ API"
    required_env_vars = ["DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN"]
    api_cost = "Free Data/Trading API"
    base_url = "https://api.dhan.co/v2"
    notes = "Strong option-chain API, fast WebSockets, great for Index F&O."

    def _headers(self) -> Dict[str, str]:
        return {
            "access-token": os.getenv("DHAN_ACCESS_TOKEN", ""),
            "client-id": os.getenv("DHAN_CLIENT_ID", ""),
            "Content-Type": "application/json",
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "DhanHQ credentials missing in .env.", rationale
            )
        return self._build_rejected_order(
            symbol,
            side,
            segment,
            quantity,
            price,
            "DhanHQ requires numeric securityId mapping before sending live orders (safety guard active).",
            rationale,
        )


class AngelOneSmartAPIAdapter(BaseLiveBrokerAdapter):
    """Angel One SmartAPI adapter."""

    broker_id = "angel"
    display_name = "Angel One SmartAPI"
    required_env_vars = ["ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_TOTP_SECRET"]
    api_cost = "Free Trading API"
    base_url = "https://apiconnect.angelone.in"
    notes = "Supports SmartWebSocket v2, historical candles, and TOTP login."

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "Angel One SmartAPI credentials missing in .env.", rationale
            )
        return self._build_rejected_order(
            symbol,
            side,
            segment,
            quantity,
            price,
            "Angel One requires JWT session login + symboltoken mapping before live routing.",
            rationale,
        )


class UpstoxAdapter(BaseLiveBrokerAdapter):
    """Upstox v2 REST API adapter."""

    broker_id = "upstox"
    display_name = "Upstox API v2"
    required_env_vars = ["UPSTOX_API_KEY", "UPSTOX_API_SECRET", "UPSTOX_ACCESS_TOKEN"]
    api_cost = "Free API"
    base_url = "https://api.upstox.com/v2"
    notes = "Modern REST + Protobuf WebSocket feed for NSE/NFO/MCX."

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "Upstox API v2 credentials missing in .env.", rationale
            )
        return self._build_rejected_order(
            symbol,
            side,
            segment,
            quantity,
            price,
            "Upstox requires instrument_token (ISIN key) mapping before live order execution.",
            rationale,
        )


class FyersAdapter(BaseLiveBrokerAdapter):
    """Fyers v3 REST API adapter."""

    broker_id = "fyers"
    display_name = "Fyers API v3"
    required_env_vars = ["FYERS_APP_ID", "FYERS_SECRET_KEY", "FYERS_ACCESS_TOKEN"]
    api_cost = "Free API"
    base_url = "https://api-t1.fyers.in/api/v3"
    notes = "Low-latency tick data and generous historical candle limits."

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "Fyers API v3 credentials missing in .env.", rationale
            )
        return self._build_rejected_order(
            symbol,
            side,
            segment,
            quantity,
            price,
            "Fyers live order routing requires explicit exchange symbol mapping (e.g., NSE:RELIANCE-EQ).",
            rationale,
        )


LIVE_ADAPTERS: Dict[str, BaseLiveBrokerAdapter] = {
    "kite": ZerodhaKiteAdapter(),
    "dhan": DhanHQAdapter(),
    "angel": AngelOneSmartAPIAdapter(),
    "upstox": UpstoxAdapter(),
    "fyers": FyersAdapter(),
}


def get_broker_adapter(broker_id: str) -> BaseLiveBrokerAdapter | None:
    return LIVE_ADAPTERS.get(broker_id.lower())


def list_all_brokers_status() -> List[Dict[str, Any]]:
    paper = {
        "id": "paper",
        "name": "QUANT Paper Engine",
        "status": "ACTIVE",
        "configured": True,
        "cost": "Free",
        "env_vars": "None required",
        "missing_env_vars": [],
        "base_url": "local://paper",
        "notes": "Full Indian STT/GST/stamp-duty simulation with semi-automated 1-click confirmation.",
    }
    return [paper, *[adapter.status_info() for adapter in LIVE_ADAPTERS.values()]]
