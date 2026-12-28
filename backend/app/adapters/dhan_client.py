"""DhanHQ v2 REST client and daily scrip-master symbol -> securityId resolver.

Uses lightweight httpx directly (no extra SDK dependency) so QUANT.exe stays small and fast.
Credentials are read strictly from environment variables (DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN)
and are NEVER logged, printed, or returned in API responses.
"""

from __future__ import annotations

import csv
import io
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx


DHAN_API_BASE = "https://api.dhan.co/v2"
DHAN_SCRIP_MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"


def _default_cache_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data" / "runtime" / "dhan_scrip_master.csv"
    return Path(__file__).resolve().parents[3] / "data" / "runtime" / "dhan_scrip_master.csv"


# Fallback well-known NSE Equity/ETF aliases when scrip master CSV hasn't been synced yet
_FALLBACK_ALIASES: Dict[str, str] = {
    "NIFTY50": "NIFTY",
    "BANKNIFTY": "BANKNIFTY",
}


class DhanScripMaster:
    """Downloads, caches, and indexes DhanHQ's free daily api-scrip-master.csv."""

    def __init__(self, cache_path: Optional[Path] = None, ttl_seconds: int = 86_400) -> None:
        self.cache_path = Path(cache_path or _default_cache_path())
        self.ttl_seconds = ttl_seconds
        # symbol (upper) -> {"security_id": str, "exchange_segment": str, "instrument": str, "trading_symbol": str}
        self._nse_eq: Dict[str, Dict[str, str]] = {}
        self.loaded_at: Optional[float] = None
        if self.cache_path.is_file():
            try:
                self._load_csv_text(self.cache_path.read_text(encoding="utf-8", errors="ignore"))
                self.loaded_at = self.cache_path.stat().st_mtime
            except Exception:
                pass

    def _load_csv_text(self, text: str) -> int:
        reader = csv.DictReader(io.StringIO(text))
        mapping: Dict[str, Dict[str, str]] = {}
        for row in reader:
            exch = (row.get("SEM_EXM_EXCH_ID") or "").strip().upper()
            seg = (row.get("SEM_SEGMENT") or "").strip().upper()
            inst = (row.get("SEM_INSTRUMENT_NAME") or "").strip().upper()
            sym = (row.get("SEM_TRADING_SYMBOL") or "").strip().upper()
            sec_id = (row.get("SEM_SMST_SECURITY_ID") or "").strip()
            if not sym or not sec_id:
                continue
            # Prefer NSE Equity (E) rows for stock/ETF resolution
            if exch == "NSE" and seg == "E" and inst in ("EQUITY", "ETF", ""):
                # Strip optional -EQ suffix if present
                clean_sym = sym[:-3] if sym.endswith("-EQ") else sym
                company_name = (row.get("SM_SYMBOL_NAME") or row.get("SEM_CUSTOM_SYMBOL") or clean_sym).strip()
                entry = {
                    "security_id": sec_id,
                    "exchange_segment": "NSE_EQ",
                    "instrument": inst or "EQUITY",
                    "trading_symbol": sym,
                    "name": company_name,
                }
                mapping[clean_sym] = entry
                if clean_sym != sym:
                    mapping[sym] = entry
            elif exch == "NSE" and seg == "I" and sym in ("NIFTY", "BANKNIFTY", "NIFTY 50", "NIFTY BANK"):
                key = "NIFTY50" if "50" in sym or sym == "NIFTY" else "BANKNIFTY"
                mapping[key] = {
                    "security_id": sec_id,
                    "exchange_segment": "IDX_I",
                    "instrument": "INDEX",
                    "trading_symbol": sym,
                    "name": "NIFTY 50 Index" if key == "NIFTY50" else "NIFTY Bank Index",
                }
        self._nse_eq = mapping
        return len(mapping)

    def sync(self, force: bool = False, timeout: float = 25.0) -> Dict[str, Any]:
        """Download fresh scrip master CSV from DhanHQ CDN and index NSE equities/ETFs."""
        if not force and self.cache_path.is_file() and (time.time() - self.cache_path.stat().st_mtime) < self.ttl_seconds:
            if not self._nse_eq:
                self._load_csv_text(self.cache_path.read_text(encoding="utf-8", errors="ignore"))
            return self.status()

        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(DHAN_SCRIP_MASTER_URL)
                resp.raise_for_status()
                text = resp.text
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Failed to download Dhan scrip master: {type(exc).__name__}: {str(exc)[:160]}",
                **self.status(),
            }

        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(text, encoding="utf-8")
        count = self._load_csv_text(text)
        self.loaded_at = time.time()
        return {"ok": True, "indexed_count": count, **self.status()}

    def lookup(self, symbol: str) -> Optional[Dict[str, str]]:
        sym = symbol.strip().upper()
        if sym in self._nse_eq:
            return self._nse_eq[sym]
        alias = _FALLBACK_ALIASES.get(sym)
        if alias and alias in self._nse_eq:
            return self._nse_eq[alias]
        return None

    def search(self, query: str, limit: int = 12) -> List[Dict[str, Any]]:
        """Search 10,000+ NSE stocks/ETFs by ticker, company name, substring, or fuzzy similarity."""
        from difflib import SequenceMatcher

        q_raw = query.strip()
        if not q_raw:
            return []
        q = q_raw.upper()
        seen = set()
        scored: List[tuple[int, float, Dict[str, Any]]] = []

        for sym, info in self._nse_eq.items():
            if sym.endswith("-EQ"):
                continue
            if sym in seen:
                continue
            name_u = (info.get("name") or sym).upper()
            rank = 0
            sim = 0.0
            if sym == q:
                rank = 100
                sim = 1.0
            elif sym.startswith(q):
                rank = 85
                sim = len(q) / max(len(sym), 1)
            elif name_u.startswith(q) or f" {q}" in name_u:
                rank = 75
                sim = len(q) / max(len(name_u), 1)
            elif q in sym:
                rank = 65
                sim = len(q) / max(len(sym), 1)
            elif q in name_u:
                rank = 55
                sim = len(q) / max(len(name_u), 1)
            elif len(q) >= 3:
                # Lightweight fuzzy match for typos like "reilance" or "tatamotor"
                r_sym = SequenceMatcher(None, q, sym).ratio()
                if r_sym >= 0.64:
                    rank = 40
                    sim = r_sym
                else:
                    # Check against first word of company name
                    first_w = name_u.split()[0] if name_u else ""
                    if first_w:
                        r_w = SequenceMatcher(None, q, first_w).ratio()
                        if r_w >= 0.68:
                            rank = 35
                            sim = r_w
            if rank > 0:
                seen.add(sym)
                # Prefer clean EQUITY/ETF/INDEX over odd series
                inst = info.get("instrument", "EQUITY")
                bonus = 5 if inst in ("EQUITY", "INDEX") else 2
                scored.append((rank + bonus, sim, {
                    "symbol": sym,
                    "name": info.get("name") or sym,
                    "security_id": info.get("security_id"),
                    "exchange_segment": info.get("exchange_segment", "NSE_EQ"),
                    "instrument": inst,
                    "source": "dhan_master",
                }))

        scored.sort(key=lambda x: (-x[0], -x[1], len(x[2]["symbol"])))
        return [item[2] for item in scored[:limit]]

    def status(self) -> Dict[str, Any]:
        return {
            "cached": self.cache_path.is_file(),
            "cache_file": self.cache_path.name,
            "indexed_symbols": len(self._nse_eq),
            "source_url": DHAN_SCRIP_MASTER_URL,
            "age_hours": round((time.time() - self.loaded_at) / 3600.0, 2) if self.loaded_at else None,
        }


def get_dhan_credentials() -> tuple[str, str]:
    return (
        os.getenv("DHAN_CLIENT_ID", "").strip(),
        os.getenv("DHAN_ACCESS_TOKEN", "").strip(),
    )


def dhan_headers() -> Dict[str, str]:
    client_id, token = get_dhan_credentials()
    return {
        "access-token": token,
        "client-id": client_id,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def is_dhan_configured() -> bool:
    client_id, token = get_dhan_credentials()
    return bool(client_id and token)


def _default_env_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / ".env"
    return Path(__file__).resolve().parents[3] / ".env"


def update_dhan_credentials(
    client_id: Optional[str] = None,
    access_token: Optional[str] = None,
    persist_env: bool = True,
    env_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Update DHAN_CLIENT_ID / DHAN_ACCESS_TOKEN in memory (no restart) and optionally persist to local .env."""
    updates: Dict[str, str] = {}
    if client_id is not None and client_id.strip():
        clean_id = client_id.strip()
        os.environ["DHAN_CLIENT_ID"] = clean_id
        updates["DHAN_CLIENT_ID"] = clean_id
    if access_token is not None and access_token.strip():
        clean_tok = access_token.strip()
        os.environ["DHAN_ACCESS_TOKEN"] = clean_tok
        updates["DHAN_ACCESS_TOKEN"] = clean_tok

    saved_to_env = False
    target = Path(env_path or _default_env_path())
    if persist_env and updates:
        existing_lines: List[str] = []
        if target.is_file():
            existing_lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
        out_lines: List[str] = []
        seen_keys = set()
        for line in existing_lines:
            stripped = line.strip()
            matched = False
            for k, v in updates.items():
                if stripped.startswith(f"{k}="):
                    out_lines.append(f"{k}={v}")
                    seen_keys.add(k)
                    matched = True
                    break
            if not matched:
                out_lines.append(line)
        for k, v in updates.items():
            if k not in seen_keys:
                out_lines.append(f"{k}={v}")
        target.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
        saved_to_env = True

    return {
        "updated_keys": sorted(updates.keys()),
        "saved_to_env": saved_to_env,
        "env_file": target.name,
        "configured": is_dhan_configured(),
    }


class DhanHQClient:
    """Thin, safe REST client for DhanHQ v2 APIs."""

    def __init__(self, scrip_master: Optional[DhanScripMaster] = None, timeout: float = 12.0) -> None:
        self.scrip_master = scrip_master or DhanScripMaster()
        self.timeout = timeout

    def _require_creds(self) -> Optional[Dict[str, Any]]:
        if not is_dhan_configured():
            client_id, token = get_dhan_credentials()
            missing = []
            if not client_id:
                missing.append("DHAN_CLIENT_ID")
            if not token:
                missing.append("DHAN_ACCESS_TOKEN")
            return {
                "ok": False,
                "status": "NOT_CONFIGURED",
                "error": f"Missing environment variable(s): {', '.join(missing)}",
            }
        return None

    def _get(self, path: str) -> Dict[str, Any]:
        err = self._require_creds()
        if err:
            return err
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(f"{DHAN_API_BASE}{path}", headers=dhan_headers())
            if resp.status_code == 401:
                return {"ok": False, "status": "AUTH_FAILED", "status_code": 401, "error": "Invalid or expired DHAN_ACCESS_TOKEN (tokens expire every 24h on Dhan)."}
            if resp.status_code >= 400:
                return {"ok": False, "status": "API_ERROR", "status_code": resp.status_code, "error": resp.text[:240]}
            return {"ok": True, "status": "OK", "data": resp.json()}
        except Exception as exc:
            return {"ok": False, "status": "NETWORK_ERROR", "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    def _post(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        err = self._require_creds()
        if err:
            return err
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(f"{DHAN_API_BASE}{path}", headers=dhan_headers(), json=payload)
            if resp.status_code == 401:
                return {"ok": False, "status": "AUTH_FAILED", "status_code": 401, "error": "Invalid or expired DHAN_ACCESS_TOKEN."}
            if resp.status_code >= 400:
                return {"ok": False, "status": "API_ERROR", "status_code": resp.status_code, "error": resp.text[:240]}
            return {"ok": True, "status": "OK", "data": resp.json()}
        except Exception as exc:
            return {"ok": False, "status": "NETWORK_ERROR", "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    def get_fund_limit(self) -> Dict[str, Any]:
        res = self._get("/fundlimit")
        if not res.get("ok"):
            return res
        d = res.get("data") or {}
        # Note: DhanHQ v2 intentionally spells this field 'availabelBalance'
        return {
            "ok": True,
            "status": "CONNECTED",
            "available_balance": float(d.get("availabelBalance", d.get("availableBalance", 0.0)) or 0.0),
            "sod_limit": float(d.get("sodLimit", 0.0) or 0.0),
            "utilized_amount": float(d.get("utilizedAmount", 0.0) or 0.0),
            "collateral_amount": float(d.get("collateralAmount", 0.0) or 0.0),
            "receivable_amount": float(d.get("receiveableAmount", d.get("receivableAmount", 0.0)) or 0.0),
            "raw": d,
        }

    def test_connection(self) -> Dict[str, Any]:
        funds = self.get_fund_limit()
        if not funds.get("ok"):
            return funds
        return {
            "ok": True,
            "status": "CONNECTED",
            "message": f"Connected to DhanHQ v2! Available balance: ₹{funds['available_balance']:,.2f}",
            "available_balance": funds["available_balance"],
        }

    def get_holdings(self) -> Dict[str, Any]:
        res = self._get("/holdings")
        # DhanHQ v2 returns HTTP 500 with DH-1111 when account simply has zero holdings
        if not res.get("ok") and "DH-1111" in str(res.get("error", "")):
            return {"ok": True, "status": "OK", "data": []}
        return res

    def get_positions(self) -> Dict[str, Any]:
        return self._get("/positions")

    def get_orders(self) -> Dict[str, Any]:
        return self._get("/orders")

    def get_trades(self) -> Dict[str, Any]:
        return self._get("/trades")

    def get_forever_orders(self) -> Dict[str, Any]:
        return self._get("/forever/all")

    def get_profile(self) -> Dict[str, Any]:
        return self._get("/profile")

    def get_account_summary(self) -> Dict[str, Any]:
        """Fetch complete live DhanHQ v2 terminal snapshot (funds, holdings, positions, orders, trades, GTT, profile)."""
        funds = self.get_fund_limit()
        if not funds.get("ok"):
            return {
                "ok": False,
                "status": funds.get("status", "ERROR"),
                "error": funds.get("error", "Could not connect to DhanHQ v2"),
                "scrip_master": self.scrip_master.status(),
            }
        holdings_res = self.get_holdings()
        positions_res = self.get_positions()
        orders_res = self.get_orders()
        trades_res = self.get_trades()
        forever_res = self.get_forever_orders()
        profile_res = self.get_profile()

        holdings = holdings_res.get("data") if (holdings_res.get("ok") and isinstance(holdings_res.get("data"), list)) else []
        positions = positions_res.get("data") if (positions_res.get("ok") and isinstance(positions_res.get("data"), list)) else []
        orders = orders_res.get("data") if (orders_res.get("ok") and isinstance(orders_res.get("data"), list)) else []
        trades = trades_res.get("data") if (trades_res.get("ok") and isinstance(trades_res.get("data"), list)) else []
        forever_orders = forever_res.get("data") if (forever_res.get("ok") and isinstance(forever_res.get("data"), list)) else []
        profile = profile_res.get("data") if (profile_res.get("ok") and isinstance(profile_res.get("data"), dict)) else {}

        return {
            "ok": True,
            "status": "CONNECTED",
            "funds": {
                "available_balance": funds.get("available_balance", 0.0),
                "sod_limit": funds.get("sod_limit", 0.0),
                "utilized_amount": funds.get("utilized_amount", 0.0),
                "collateral_amount": funds.get("collateral_amount", 0.0),
                "receivable_amount": funds.get("receivable_amount", 0.0),
            },
            "holdings": holdings,
            "positions": positions,
            "orders": orders,
            "trades": trades,
            "forever_orders": forever_orders,
            "profile": {
                "token_validity": profile.get("tokenValidity"),
                "active_segment": profile.get("activeSegment"),
                "ddpi": profile.get("ddpi"),
                "mtf": profile.get("mtf"),
                "data_plan": profile.get("dataPlan"),
                "data_validity": profile.get("dataValidity"),
            },
            "counts": {
                "holdings": len(holdings),
                "positions": len(positions),
                "orders": len(orders),
                "trades": len(trades),
                "forever_orders": len(forever_orders),
            },
            "scrip_master": self.scrip_master.status(),
        }

    def get_ltp(self, symbols: List[str]) -> Dict[str, Any]:
        sec_map: Dict[str, List[int]] = {}
        unresolved: List[str] = []
        id_to_sym: Dict[str, str] = {}
        for s in symbols:
            info = self.scrip_master.lookup(s)
            if not info:
                unresolved.append(s.upper())
                continue
            seg = info["exchange_segment"]
            sec_id = int(info["security_id"])
            sec_map.setdefault(seg, []).append(sec_id)
            id_to_sym[f"{seg}:{sec_id}"] = s.upper()
        if not sec_map:
            return {
                "ok": False,
                "status": "NO_SECURITY_IDS",
                "error": "No matching Dhan securityIds found. Click 'Sync Scrip Master' first.",
                "unresolved": unresolved,
            }
        res = self._post("/marketfeed/ltp", sec_map)
        if not res.get("ok"):
            if res.get("status_code") == 401:
                return {
                    "ok": False,
                    "status": "DATA_API_NOT_SUBSCRIBED",
                    "status_code": 401,
                    "error": "Dhan Market Data API is not enabled on this token. QUANT keeps free yfinance active for ₹0 NSE data.",
                }
            return res
        raw_data = (res.get("data") or {}).get("data") or {}
        quotes: Dict[str, float] = {}
        for seg, items in raw_data.items():
            if not isinstance(items, dict):
                continue
            for sec_id, body in items.items():
                sym = id_to_sym.get(f"{seg}:{sec_id}", sec_id)
                if isinstance(body, dict) and "last_price" in body:
                    quotes[sym] = float(body["last_price"])
        return {"ok": True, "status": "OK", "quotes": quotes, "unresolved": unresolved}

    def place_order(
        self,
        symbol: str,
        transaction_type: str,
        exchange_segment: str,
        product_type: str,
        quantity: int,
        correlation_id: str,
        order_type: str = "MARKET",
        price: float = 0.0,
    ) -> Dict[str, Any]:
        info = self.scrip_master.lookup(symbol)
        if not info:
            return {
                "ok": False,
                "status": "UNKNOWN_SECURITY_ID",
                "error": f"Security ID for '{symbol}' not found in Dhan scrip master. Sync scrip master first.",
            }
        client_id, _ = get_dhan_credentials()
        payload = {
            "dhanClientId": client_id,
            "correlationId": correlation_id,
            "transactionType": transaction_type.upper(),
            "exchangeSegment": exchange_segment,
            "productType": product_type,
            "orderType": order_type.upper(),
            "validity": "DAY",
            "securityId": info["security_id"],
            "quantity": int(quantity),
            "disclosedQuantity": 0,
            "price": round(float(price), 2) if order_type.upper() == "LIMIT" else 0,
            "triggerPrice": 0,
            "afterMarketOrder": False,
        }
        return self._post("/orders", payload)

    def get_status(self) -> Dict[str, Any]:
        client_id, _ = get_dhan_credentials()
        masked_id = f"{'*' * max(0, len(client_id) - 4)}{client_id[-4:]}" if client_id else ""
        return {
            "broker": "dhan",
            "configured": is_dhan_configured(),
            "client_id_masked": masked_id or None,
            "base_url": DHAN_API_BASE,
            "websocket_url": "wss://api-feed.dhan.co?version=2",
            "scrip_master": self.scrip_master.status(),
            "required_env_vars": ["DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN"],
        }


# Shared singleton for FastAPI + DhanHQAdapter
dhan_scrip_master = DhanScripMaster()
dhan_client = DhanHQClient(scrip_master=dhan_scrip_master)
