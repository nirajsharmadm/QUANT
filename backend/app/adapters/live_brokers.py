"""Live Indian broker REST adapters with strict safety guards (MAX_LIVE_ORDER_INR, dry-run, idempotency).

All credentials are read strictly from environment variables. By default LIVE_DRY_RUN=true so
no real money order can ever leave your PC until you explicitly opt in and verify dry-run payloads.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from typing import Any, Dict, List

import httpx

from app.adapters.base import BrokerAdapter
from app.adapters.indian_costs import calculate_indian_costs
from app.core.models import Order, OrderStatus, OrderType, Segment, Side


def _env_present(*keys: str) -> bool:
    return all(bool(os.getenv(k, "").strip()) for k in keys)


def get_live_safety_config() -> Dict[str, Any]:
    dry_run = os.getenv("LIVE_DRY_RUN", "true").lower() in ("1", "true", "yes")
    max_order_inr = float(os.getenv("MAX_LIVE_ORDER_INR", "10000"))
    return {
        "dry_run": dry_run,
        "max_live_order_inr": max_order_inr,
        "idempotency_enabled": True,
        "instrument_master_sources": {
            "dhan": "https://images.dhan.co/api-data/api-scrip-master.csv",
            "angel": "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
            "fyers": "https://public.fyers.in/sym_details/NSE_CM.csv",
            "upstox": "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
        },
    }


def make_idempotency_key(symbol: str, side: Side, quantity: int, price: float, bucket: str = "") -> str:
    raw = f"{symbol}:{side.value}:{quantity}:{round(price, 1)}:{bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


class BaseLiveBrokerAdapter(BrokerAdapter):
    """Shared safety guard, dry-run builder & status reporting for live Indian brokers."""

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
        safety = get_live_safety_config()
        return {
            "id": self.broker_id,
            "name": self.display_name,
            "status": "CONFIGURED" if configured else "READY_TO_CONNECT",
            "configured": configured,
            "dry_run": safety["dry_run"],
            "max_live_order_inr": safety["max_live_order_inr"],
            "cost": self.api_cost,
            "env_vars": ", ".join(self.required_env_vars),
            "missing_env_vars": self.missing_env_vars(),
            "base_url": self.base_url,
            "notes": self.notes,
        }

    def build_order_payload(
        self, symbol: str, side: Side, segment: Segment, quantity: int, price: float
    ) -> Dict[str, Any]:
        """Construct vendor-specific REST order payload for dry-run inspection."""
        product = "CNC" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "MIS"
        exchange = "NFO" if segment in (Segment.FUT, Segment.OPT) else "NSE"
        return {
            "broker": self.broker_id,
            "exchange": exchange,
            "symbol": symbol,
            "side": side.value,
            "quantity": quantity,
            "product": product,
            "order_type": "MARKET",
            "estimated_value_inr": round(quantity * price, 2),
        }

    def dry_run_order(
        self, symbol: str, side: Side, segment: Segment, quantity: int, price: float
    ) -> Dict[str, Any]:
        """Validate a live order payload against safety caps WITHOUT touching any broker API."""
        safety = get_live_safety_config()
        est_value = round(quantity * price, 2)
        cap = float(safety["max_live_order_inr"])
        idem_key = make_idempotency_key(symbol, side, quantity, price)
        within_cap = est_value <= cap
        return {
            "broker": self.broker_id,
            "dry_run": True,
            "idempotency_key": idem_key,
            "within_max_order_cap": within_cap,
            "max_live_order_inr": cap,
            "estimated_value_inr": est_value,
            "would_route": bool(self.is_configured and within_cap and not safety["dry_run"]),
            "costs": calculate_indian_costs(segment, side, quantity, price).model_dump(),
            "payload": self.build_order_payload(symbol, side, segment, quantity, price),
            "safety_message": (
                "BLOCKED: Order exceeds MAX_LIVE_ORDER_INR safety cap."
                if not within_cap
                else ("Dry-run OK (LIVE_DRY_RUN=true — no real order sent)." if safety["dry_run"] else "Payload valid.")
            ),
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

    def _guard_live_order(
        self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = ""
    ) -> Order | None:
        safety = get_live_safety_config()
        est_value = quantity * price
        if not self.is_configured:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, f"{self.display_name} credentials missing in .env.", rationale
            )
        if safety["dry_run"]:
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, "LIVE_DRY_RUN=true safety guard blocked live execution.", rationale
            )
        if est_value > float(safety["max_live_order_inr"]):
            return self._build_rejected_order(
                symbol,
                side,
                segment,
                quantity,
                price,
                f"Order ₹{est_value:,.0f} exceeds MAX_LIVE_ORDER_INR cap (₹{safety['max_live_order_inr']:,.0f}).",
                rationale,
            )
        return None

    def ping(self) -> Dict[str, Any]:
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
            "message": f"{self.display_name} credentials detected. Dry-run={get_live_safety_config()['dry_run']}.",
        }


class ZerodhaKiteAdapter(BaseLiveBrokerAdapter):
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
        blocked = self._guard_live_order(symbol, side, segment, quantity, price, rationale)
        if blocked:
            return blocked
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
    broker_id = "dhan"
    display_name = "DhanHQ API"
    required_env_vars = ["DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN"]
    api_cost = "Free Trading API"
    base_url = "https://api.dhan.co/v2"
    notes = "DhanHQ v2 integrated (scrip master + funds + holdings + positions + guarded orders). Note: check Dhan pricing for Market Data APIs."

    def ping(self) -> Dict[str, Any]:
        from app.adapters.dhan_client import dhan_client
        if not self.is_configured:
            return super().ping()
        return dhan_client.test_connection()

    def build_order_payload(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float) -> Dict[str, Any]:
        from app.adapters.dhan_client import dhan_scrip_master
        info = dhan_scrip_master.lookup(symbol)
        exch_seg = "NSE_FNO" if segment in (Segment.FUT, Segment.OPT) else (info["exchange_segment"] if info else "NSE_EQ")
        return {
            "dhanClientId": "CONFIGURED_FROM_ENV",
            "correlationId": make_idempotency_key(symbol, side, quantity, price),
            "transactionType": side.value,
            "exchangeSegment": exch_seg,
            "productType": "CNC" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "INTRADAY",
            "orderType": "MARKET",
            "validity": "DAY",
            "tradingSymbol": symbol,
            "securityId": info["security_id"] if info else "SYNC_SCRIP_MASTER_FIRST",
            "quantity": quantity,
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        from app.adapters.dhan_client import dhan_client
        blocked = self._guard_live_order(symbol, side, segment, quantity, price, rationale)
        if blocked:
            return blocked
        exch_seg = "NSE_FNO" if segment in (Segment.FUT, Segment.OPT) else "NSE_EQ"
        product = "CNC" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "INTRADAY"
        corr_id = make_idempotency_key(symbol, side, quantity, price)
        res = dhan_client.place_order(
            symbol=symbol,
            transaction_type=side.value,
            exchange_segment=exch_seg,
            product_type=product,
            quantity=quantity,
            correlation_id=corr_id,
            order_type="MARKET",
            price=price,
        )
        if not res.get("ok"):
            return self._build_rejected_order(
                symbol, side, segment, quantity, price, f"DhanHQ error: {res.get('error', res.get('status'))}", rationale
            )
        order_data = res.get("data") or {}
        return Order(
            order_id=str(order_data.get("orderId", corr_id)),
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


class AngelOneSmartAPIAdapter(BaseLiveBrokerAdapter):
    broker_id = "angel"
    display_name = "Angel One SmartAPI"
    required_env_vars = ["ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_TOTP_SECRET"]
    api_cost = "Free Trading API"
    base_url = "https://apiconnect.angelone.in"
    notes = "Supports SmartWebSocket v2, historical candles, and TOTP login."

    def build_order_payload(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float) -> Dict[str, Any]:
        return {
            "variety": "NORMAL",
            "tradingsymbol": f"{symbol}-EQ",
            "symboltoken": "LOOKUP_FROM_ANGEL_SCRIP_MASTER_JSON",
            "transactiontype": side.value,
            "exchange": "NFO" if segment in (Segment.FUT, Segment.OPT) else "NSE",
            "ordertype": "MARKET",
            "producttype": "DELIVERY" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "INTRADAY",
            "duration": "DAY",
            "quantity": str(quantity),
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        blocked = self._guard_live_order(symbol, side, segment, quantity, price, rationale)
        if blocked:
            return blocked
        return self._build_rejected_order(
            symbol, side, segment, quantity, price,
            "Angel One requires JWT session login + symboltoken mapping before live routing.", rationale,
        )


class UpstoxAdapter(BaseLiveBrokerAdapter):
    broker_id = "upstox"
    display_name = "Upstox API v2"
    required_env_vars = ["UPSTOX_API_KEY", "UPSTOX_API_SECRET", "UPSTOX_ACCESS_TOKEN"]
    api_cost = "Free API"
    base_url = "https://api.upstox.com/v2"
    notes = "Modern REST + Protobuf WebSocket feed for NSE/NFO/MCX."

    def build_order_payload(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float) -> Dict[str, Any]:
        return {
            "quantity": quantity,
            "product": "D" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "I",
            "validity": "DAY",
            "price": 0,
            "instrument_token": f"NSE_EQ|LOOKUP_ISIN_{symbol}",
            "order_type": "MARKET",
            "transaction_type": side.value,
            "is_amo": False,
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        blocked = self._guard_live_order(symbol, side, segment, quantity, price, rationale)
        if blocked:
            return blocked
        return self._build_rejected_order(
            symbol, side, segment, quantity, price,
            "Upstox requires instrument_token (ISIN key) mapping before live order execution.", rationale,
        )


class FyersAdapter(BaseLiveBrokerAdapter):
    broker_id = "fyers"
    display_name = "Fyers API v3"
    required_env_vars = ["FYERS_APP_ID", "FYERS_SECRET_KEY", "FYERS_ACCESS_TOKEN"]
    api_cost = "Free API"
    base_url = "https://api-t1.fyers.in/api/v3"
    notes = "Low-latency tick data and generous historical candle limits."

    def build_order_payload(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float) -> Dict[str, Any]:
        return {
            "symbol": f"NSE:{symbol}-EQ",
            "qty": quantity,
            "type": 2,
            "side": 1 if side == Side.BUY else -1,
            "productType": "CNC" if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM) else "INTRADAY",
            "validity": "DAY",
        }

    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        blocked = self._guard_live_order(symbol, side, segment, quantity, price, rationale)
        if blocked:
            return blocked
        return self._build_rejected_order(
            symbol, side, segment, quantity, price,
            "Fyers live order routing requires verified NSE symbol master before live execution.", rationale,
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
    safety = get_live_safety_config()
    paper = {
        "id": "paper",
        "name": "QUANT Paper Engine",
        "status": "ACTIVE",
        "configured": True,
        "dry_run": False,
        "max_live_order_inr": safety["max_live_order_inr"],
        "cost": "Free",
        "env_vars": "None required",
        "missing_env_vars": [],
        "base_url": "local://paper",
        "notes": "Full Indian STT/GST/stamp-duty/DP-charge simulation with 1-click confirmation.",
    }
    return [paper, *[adapter.status_info() for adapter in LIVE_ADAPTERS.values()]]
