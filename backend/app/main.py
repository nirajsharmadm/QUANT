"""FastAPI REST + WebSocket server for QUANT — Indian Market Quant Trading Terminal."""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.adapters.free_data import FreeIndianMarketDataAdapter
from app.adapters.fundamentals import FundamentalsProvider
from app.adapters.indian_costs import calculate_indian_costs
from app.adapters.live_brokers import get_broker_adapter, get_live_safety_config, list_all_brokers_status
from app.adapters.paper_broker import PaperBroker
from app.core.alerts import AlertDispatcher, build_wa_me_link
from app.core.config import RiskConfig
from app.core.market_hours import get_indian_market_status, get_us_market_status
from app.core.models import AlertItem, OrderStatus, OrderType, Segment, Side
from app.core.privacy import get_privacy_status, is_pin_enabled, issue_session_token, verify_pin, verify_session_token
from app.core.storage import QuantDatabase
from app.core.universe import GLOBAL_PREVIEW_UNIVERSE, TRADABLE_SYMBOLS, UNIVERSE_BY_SYMBOL
from app.engine.backtest import run_backtest
from app.engine.backtest_7gate import run_seven_gate_backtest
from app.engine.exit_triggers import evaluate_exit_triggers
from app.engine.greeks import build_option_chain_snapshot, compute_strategy_payoff
from app.engine.indicators import compute_full_indicators, simulate_market_depth
from app.engine.journal import compute_trade_journal_stats
from app.engine.mtf import compute_mtf_confluence
from app.engine.optimizer import optimize_portfolio
from app.engine.regime import detect_market_regime
from app.engine.risk import compute_correlation_matrix, compute_portfolio_risk_snapshot, run_stress_tests
from app.engine.scanner import run_intraday_scanner
from app.engine.signals import generate_signals


IST = timezone(timedelta(hours=5, minutes=30))


class TerminalState:
    """Holds live runtime state backed by durable SQLite persistence & non-blocking live sync."""

    def __init__(self, db: Optional[QuantDatabase] = None, async_init: bool = True) -> None:
        self.db = db or QuantDatabase()
        self.alert_dispatcher = AlertDispatcher()
        self.fundamentals = FundamentalsProvider()
        saved_cfg = self.db.load_config()
        self.config = saved_cfg or RiskConfig.from_env()
        if not saved_cfg:
            self.db.save_config(self.config)
        # Non-blocking background sync so QUANT.exe launches in < 1 second!
        self.data = FreeIndianMarketDataAdapter(provider=self.config.data_provider, async_init=async_init)
        had_portfolio = self.db.has_portfolio()
        self.broker = PaperBroker(config=self.config, quotes=self.data.quotes, db=self.db)
        self.last_tick_at = datetime.now(IST).strftime("%H:%M:%S IST")
        self.auto_scan_enabled = os.getenv("AUTO_SCAN_ENABLED", "true").lower() in ("1", "true", "yes")
        self.auto_scan_interval_sec = max(60, int(os.getenv("AUTO_SCAN_INTERVAL_SEC", "180")))
        self.auto_scan_runs = 0
        self.last_auto_scan_ist: Optional[str] = None
        self._dash_cache: Optional[Dict[str, Any]] = None
        self._dash_cache_ts: float = 0.0
        self._dash_lock = threading.Lock()
        if not had_portfolio:
            self._seed_pending_proposals()
        if self.db.get_stats()["counts"]["signal_journal"] == 0:
            self.snapshot_signals_to_journal(limit=5)

    def invalidate_dashboard_cache(self) -> None:
        with self._dash_lock:
            self._dash_cache = None
            self._dash_cache_ts = 0.0

    def _seed_pending_proposals(self) -> None:
        returns_df = self.data.get_returns()
        regime = detect_market_regime(returns_df, self.data.prices_df, self.data.india_vix)
        nav = self.broker.get_nav(self.data.quotes)
        signals = generate_signals(
            self.data.prices_df,
            self.data.ohlc_history,
            self.data.quotes,
            regime,
            nav,
            self.config,
        )
        top_buys = [s for s in signals if s.action in ("STRONG_BUY", "BUY") and s.suggested_qty > 0][:2]
        for sig in top_buys:
            self.broker.stage_or_execute_order(
                symbol=sig.symbol,
                side=Side.BUY,
                quantity=min(sig.suggested_qty, max(1, int((nav * 0.05) / max(sig.ltp, 1.0)))),
                quotes=self.data.quotes,
                segment=sig.segment,
                order_type=OrderType.MARKET,
                rationale=f"[Auto-Proposal] {sig.rationale}",
                source_signal_id=sig.signal_id,
                stop_loss=sig.stop_loss,
                target=sig.target,
                force_execute=False,
                circuit_breaker_active=False,
            )

    def snapshot_signals_to_journal(self, limit: int = 8) -> int:
        returns_df = self.data.get_returns()
        regime = detect_market_regime(returns_df, self.data.prices_df, self.data.india_vix)
        nav = self.broker.get_nav(self.data.quotes)
        signals = generate_signals(
            self.data.prices_df,
            self.data.ohlc_history,
            self.data.quotes,
            regime,
            nav,
            self.config,
        )
        return self.db.log_signals(signals[:limit], regime.label)

    def run_auto_scan_once(self) -> int:
        """Local background scan: logs A+ signals & exit triggers to SQLite (no external spam)."""
        returns_df = self.data.get_returns()
        regime = detect_market_regime(returns_df, self.data.prices_df, self.data.india_vix)
        positions = self.broker.get_positions(self.data.quotes)
        risk, _ = compute_portfolio_risk_snapshot(
            positions,
            self.broker.cash_inr,
            self.broker.realized_pnl_inr,
            returns_df,
            self.config,
            self.broker.equity_curve,
            self.broker.get_day_pnl(self.data.quotes),
        )
        signals = generate_signals(
            self.data.prices_df,
            self.data.ohlc_history,
            self.data.quotes,
            regime,
            risk.nav_inr,
            self.config,
        )
        exits = evaluate_exit_triggers(positions, self.data.ohlc_history)
        logged = 0
        now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        # Log critical/high exits locally (without touching WhatsApp as requested)
        for tr in exits:
            if tr.get("urgency") in ("CRITICAL", "HIGH"):
                self.db.log_alert(
                    {
                        "fired_at_ist": now_ist,
                        "level": "CRITICAL" if tr["urgency"] == "CRITICAL" else "WARNING",
                        "category": "AUTO_EXIT",
                        "title": f"{tr['trigger_type']} · {tr['symbol']}",
                        "message": tr["message"],
                        "symbol": tr["symbol"],
                        "channels": "in_app",
                        "delivered_ok": True,
                        "wa_link": None,
                    }
                )
                logged += 1
        # Keep fresh A+ journal snapshot
        top_a_plus = [s for s in signals if s.conviction_tier == "A+_TRIGGER"][:4]
        if top_a_plus:
            self.db.log_signals(top_a_plus, regime.label)
            logged += len(top_a_plus)
        self.auto_scan_runs += 1
        self.last_auto_scan_ist = now_ist
        return logged

    def build_dashboard(self, force: bool = False) -> Dict[str, Any]:
        now_mono = time.monotonic()
        if not force:
            with self._dash_lock:
                if self._dash_cache is not None and (now_mono - self._dash_cache_ts) < 3.0:
                    return self._dash_cache
        returns_df = self.data.get_returns()
        regime = detect_market_regime(returns_df, self.data.prices_df, self.data.india_vix)
        raw_positions = self.broker.get_positions(self.data.quotes)
        day_pnl = self.broker.get_day_pnl(self.data.quotes)
        risk, comp_var_map = compute_portfolio_risk_snapshot(
            positions=raw_positions,
            cash_inr=self.broker.cash_inr,
            realized_pnl_inr=self.broker.realized_pnl_inr,
            returns_df=returns_df,
            config=self.config,
            equity_curve=self.broker.equity_curve,
            day_pnl_inr=day_pnl,
        )
        positions = self.broker.get_positions(self.data.quotes, comp_var_map)
        stress = run_stress_tests(positions, risk.nav_inr)
        signals = generate_signals(
            self.data.prices_df,
            self.data.ohlc_history,
            self.data.quotes,
            regime,
            risk.nav_inr,
            self.config,
        )
        # Attach cached fundamentals / Gate 8 earnings status without slowing down polls
        for sig in signals:
            fund = self.fundamentals.get_fundamentals(sig.symbol, allow_network=False)
            sig.earnings_days_away = fund.get("earnings_days_away")
            sig.earnings_safe = bool(fund.get("earnings_safe", True))
            sig.pe_ratio = fund.get("pe_ratio")
            sig.roe_pct = fund.get("roe_pct")

        corr_symbols = ["NIFTY50", "RELIANCE", "HDFCBANK", "ICICIBANK", "TCS", "LT", "SUNPHARMA", "GOLDBEES"]
        corr = compute_correlation_matrix(returns_df, corr_symbols)

        alerts: List[AlertItem] = []
        for idx, msg in enumerate(risk.alerts):
            alerts.append(
                AlertItem(
                    id=f"ALT-R{idx}",
                    level="CRITICAL" if "CRITICAL" in msg else "WARNING",
                    title="Risk Limit Alert",
                    message=msg,
                )
            )
        for sig in signals[:3]:
            if sig.conviction_tier == "A+_TRIGGER":
                alerts.append(
                    AlertItem(
                        id=f"ALT-{sig.symbol}",
                        level="OPPORTUNITY",
                        title=f"A+ Signal · {sig.symbol}",
                        message=f"{sig.gates_passed}/{sig.gates_total} Gates | EV +₹{sig.expected_value_inr:,.0f} | Entry ₹{sig.entry:,.2f}",
                        symbol=sig.symbol,
                    )
                )

        eq_series = [
            {"idx": i + 1, "nav_inr": round(val, 2)}
            for i, val in enumerate(self.broker.equity_curve[-60:])
        ]
        pending_orders = [o for o in self.broker.orders if o.status == OrderStatus.PENDING_APPROVAL]
        exit_triggers = evaluate_exit_triggers(positions, self.data.ohlc_history)
        payload = {
            "timestamp_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "data_source": self.data.source_label,
            "mode": self.config.mode,
            "config": self.config.model_dump(),
            "regime": regime.model_dump(),
            "risk": risk.model_dump(),
            "positions": [p.model_dump() for p in positions],
            "quotes": {k: v.model_dump() for k, v in self.data.quotes.items()},
            "signals": [s.model_dump() for s in signals],
            "exit_triggers": exit_triggers,
            "stress_tests": [st.model_dump() for st in stress],
            "correlation": corr,
            "equity_curve": eq_series,
            "pending_orders": [o.model_dump() for o in pending_orders],
            "orders": [o.model_dump() for o in self.broker.orders[:50]],
            "alerts": [a.model_dump() for a in alerts],
            "brokers": list_all_brokers_status(),
            "broker_safety": get_live_safety_config(),
            "data_status": self.data.get_status(),
            "iv_metrics": self.data.get_iv_metrics(),
            "market_session": get_indian_market_status(),
            "us_session": get_us_market_status(),
            "macro_events": self.fundamentals.get_macro_events(),
            "storage": self.db.get_stats(),
            "signal_journal": self.db.load_signal_journal(limit=25),
            "journal_stats": compute_trade_journal_stats(self.broker.orders),
            "alert_status": self.alert_dispatcher.get_status(),
            "alert_history": self.db.load_alert_history(limit=25),
            "auto_scanner": {
                "enabled": self.auto_scan_enabled,
                "interval_sec": self.auto_scan_interval_sec,
                "runs": self.auto_scan_runs,
                "last_run_ist": self.last_auto_scan_ist,
            },
            "privacy": get_privacy_status(),
            "global_preview": GLOBAL_PREVIEW_UNIVERSE,
        }
        with self._dash_lock:
            self._dash_cache = payload
            self._dash_cache_ts = time.monotonic()
        return payload


state = TerminalState(async_init=True)
_stop_event = threading.Event()


def _auto_scanner_worker() -> None:
    # Wait briefly for initial non-blocking sync
    if _stop_event.wait(12.0):
        return
    while not _stop_event.is_set():
        if state.auto_scan_enabled:
            try:
                if get_indian_market_status()["is_open"]:
                    state.data.refresh_live_data(period="1y")
                state.run_auto_scan_once()
            except Exception:
                pass
        if _stop_event.wait(state.auto_scan_interval_sec):
            return


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _stop_event.clear()
    worker = threading.Thread(target=_auto_scanner_worker, daemon=True)
    worker.start()
    yield
    _stop_event.set()


app = FastAPI(
    title="QUANT — Indian Market Quant Trading Terminal",
    version="0.2.0",
    description="Aladdin-inspired institutional risk analytics, 25+ indicators, 7-gate profit filter, F&O Greeks, 3-5Y backtesting & paper execution.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_PUBLIC_PATHS = {"/api/health", "/api/privacy/status", "/api/privacy/verify-pin"}


@app.middleware("http")
async def pin_auth_middleware(request: Request, call_next):
    """Enforce optional QUANT_ACCESS_PIN across all /api/* routes when configured."""
    path = request.url.path
    if is_pin_enabled() and path.startswith("/api/") and path not in _PUBLIC_PATHS:
        token = request.headers.get("X-Quant-Token", "")
        if not verify_session_token(token):
            return JSONResponse(status_code=401, content={"detail": "PIN required", "pin_required": True})
    return await call_next(request)


# --- Request Models ---
class StageOrderRequest(BaseModel):
    symbol: str
    side: Side = Side.BUY
    quantity: int = Field(gt=0)
    segment: Optional[Segment] = None
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    rationale: str = ""
    source_signal_id: Optional[str] = None
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    execute_immediately: bool = False


class PayoffLegRequest(BaseModel):
    option_type: str = "CE"
    side: str = "BUY"
    strike: float
    premium: float
    lots: int = 1
    days_to_expiry: int = 7
    iv_pct: float = 14.0


class PayoffRequest(BaseModel):
    symbol: str = "NIFTY50"
    legs: List[PayoffLegRequest]


class OptimizerRequest(BaseModel):
    method: str = "max_sharpe"
    max_weight: float = Field(default=0.25, ge=0.10, le=1.0)
    symbols: Optional[List[str]] = None


class BacktestRequest(BaseModel):
    strategy: str = "momentum_rotation"
    lookback: int = Field(default=20, ge=5, le=90)
    top_n: int = Field(default=4, ge=2, le=10)


class SevenGateBacktestRequest(BaseModel):
    symbol: str = "RELIANCE"
    period: str = "3y"
    initial_capital_inr: float = Field(default=10_000.0, ge=1000.0)
    risk_per_trade_pct: float = Field(default=1.5, ge=0.25, le=5.0)
    min_gates: int = Field(default=5, ge=3, le=6)
    include_dp_charge: bool = True
    market: str = "IN"


class DryRunOrderRequest(BaseModel):
    broker_id: str = "dhan"
    symbol: str = "TATASTEEL"
    side: Side = Side.BUY
    quantity: int = Field(default=10, gt=0)
    price: Optional[float] = None


class PinVerifyRequest(BaseModel):
    pin: str = ""


# --- Core Endpoints ---
@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "QUANT",
        "mode": state.config.mode,
        "pin_required": is_pin_enabled(),
        "time_ist": datetime.now(IST).isoformat(),
    }


@app.get("/api/privacy/status")
def get_privacy() -> Dict[str, Any]:
    return get_privacy_status()


@app.post("/api/privacy/verify-pin")
def verify_privacy_pin(req: PinVerifyRequest) -> Dict[str, Any]:
    valid = verify_pin(req.pin)
    return {
        "valid": valid,
        "token": issue_session_token() if valid else None,
        "status": get_privacy_status(),
    }


@app.get("/api/dashboard")
def get_dashboard() -> Dict[str, Any]:
    return state.build_dashboard()


@app.get("/api/market/sessions")
def get_market_sessions() -> Dict[str, Any]:
    return {"IN": get_indian_market_status(), "US": get_us_market_status()}


@app.get("/api/quotes")
def get_quotes() -> Dict[str, Any]:
    return {
        "timestamp_ist": datetime.now(IST).strftime("%H:%M:%S IST"),
        "india_vix": state.data.india_vix,
        "quotes": {k: v.model_dump() for k, v in state.data.quotes.items()},
    }


@app.get("/api/ohlc/{symbol}")
def get_ohlc(symbol: str, tail: int = 90) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    return {"symbol": sym, "bars": state.data.get_ohlc(sym, tail=tail)}


@app.get("/api/intraday/{symbol}")
def get_intraday(symbol: str, interval: str = "15m", period: str = "5d") -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    return state.data.fetch_intraday_ohlc(sym, interval=interval, period=period)


@app.get("/api/data/status")
def get_data_status() -> Dict[str, Any]:
    return state.data.get_status()


@app.post("/api/data/refresh")
def refresh_market_data(period: str = "1y") -> Dict[str, Any]:
    status = state.data.refresh_live_data(period=period)
    state.snapshot_signals_to_journal(limit=5)
    state.invalidate_dashboard_cache()
    return {"status": status, "dashboard": state.build_dashboard(force=True)}


@app.get("/api/scanner/status")
def get_auto_scanner_status() -> Dict[str, Any]:
    return {
        "enabled": state.auto_scan_enabled,
        "interval_sec": state.auto_scan_interval_sec,
        "runs": state.auto_scan_runs,
        "last_run_ist": state.last_auto_scan_ist,
    }


@app.post("/api/scanner/run-now")
def trigger_auto_scan_now() -> Dict[str, Any]:
    logged = state.run_auto_scan_once()
    state.invalidate_dashboard_cache()
    return {"logged": logged, "dashboard": state.build_dashboard(force=True)}


@app.get("/api/storage/stats")
def get_storage_stats() -> Dict[str, Any]:
    return state.db.get_stats()


@app.get("/api/signals/journal")
def get_signal_journal(limit: int = 40) -> Dict[str, Any]:
    return {"entries": state.db.load_signal_journal(limit=max(1, min(limit, 200)))}


@app.get("/api/journal/performance")
def get_journal_performance() -> Dict[str, Any]:
    return compute_trade_journal_stats(state.broker.orders)


@app.post("/api/signals/journal/snapshot")
def snapshot_signal_journal(limit: int = 8) -> Dict[str, Any]:
    count = state.snapshot_signals_to_journal(limit=max(1, min(limit, 20)))
    state.invalidate_dashboard_cache()
    return {"logged": count, "dashboard": state.build_dashboard(force=True)}


@app.post("/api/account/reset")
def reset_paper_account() -> Dict[str, Any]:
    state.broker.reset_account(state.data.quotes)
    state._seed_pending_proposals()
    state.invalidate_dashboard_cache()
    return {"status": "reset", "dashboard": state.build_dashboard(force=True)}


# --- Alerts ---
@app.get("/api/alerts/status")
def get_alerts_status() -> Dict[str, Any]:
    return state.alert_dispatcher.get_status()


@app.get("/api/alerts/history")
def get_alerts_history(limit: int = 40) -> Dict[str, Any]:
    return {"entries": state.db.load_alert_history(limit=max(1, min(limit, 200)))}


@app.post("/api/alerts/evaluate")
def evaluate_alerts(force: bool = True) -> Dict[str, Any]:
    returns_df = state.data.get_returns()
    regime = detect_market_regime(returns_df, state.data.prices_df, state.data.india_vix)
    positions = state.broker.get_positions(state.data.quotes)
    risk, _ = compute_portfolio_risk_snapshot(
        positions,
        state.broker.cash_inr,
        state.broker.realized_pnl_inr,
        returns_df,
        state.config,
        state.broker.equity_curve,
        state.broker.get_day_pnl(state.data.quotes),
    )
    signals = generate_signals(
        state.data.prices_df,
        state.data.ohlc_history,
        state.data.quotes,
        regime,
        risk.nav_inr,
        state.config,
    )
    exit_triggers = evaluate_exit_triggers(positions, state.data.ohlc_history)
    fired = state.alert_dispatcher.evaluate_triggers(risk, signals, exit_triggers=exit_triggers, force=force)
    for rec in fired:
        state.db.log_alert(rec)
    state.invalidate_dashboard_cache()
    return {"fired_count": len(fired), "fired": fired, "dashboard": state.build_dashboard(force=True)}


@app.post("/api/alerts/test")
def send_test_alert() -> Dict[str, Any]:
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    title = "QUANT Test Alert (₹0 Free Stack)"
    msg = "Alert pipeline verified locally in SQLite."
    delivery = state.alert_dispatcher.dispatch(title, msg, level="INFO")
    record = {
        "fired_at_ist": now_ist,
        "level": "INFO",
        "category": "TEST",
        "title": title,
        "message": msg,
        "symbol": None,
        "channels": ",".join(delivery["channels"]),
        "delivered_ok": delivery["delivered_ok"],
        "wa_link": delivery.get("wa_link"),
    }
    state.db.log_alert(record)
    state.invalidate_dashboard_cache()
    return {"delivery": delivery, "record": record, "dashboard": state.build_dashboard(force=True)}


@app.get("/api/alerts/wa-link")
def get_signal_wa_link(symbol: str) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    returns_df = state.data.get_returns()
    regime = detect_market_regime(returns_df, state.data.prices_df, state.data.india_vix)
    nav = state.broker.get_nav(state.data.quotes)
    signals = generate_signals(state.data.prices_df, state.data.ohlc_history, state.data.quotes, regime, nav, state.config)
    sig = next((s for s in signals if s.symbol == sym), None)
    if not sig:
        raise HTTPException(status_code=404, detail=f"No signal computed for {sym}")
    text = (
        f"*[QUANT · {sig.conviction_tier}]* {sig.action} {sig.symbol}\n"
        f"Entry: ₹{sig.entry:,.2f} | SL: ₹{sig.stop_loss:,.2f} | Target: ₹{sig.target:,.2f}\n"
        f"R:R {sig.risk_reward:.2f}x | Gates {sig.gates_passed}/{sig.gates_total} | Win% {sig.win_prob_pct:.0f}% | EV +₹{sig.expected_value_inr:,.0f}\n"
        f"Qty: {sig.suggested_qty} | Fees: ₹{sig.estimated_cost_inr:.2f}"
    )
    return {"symbol": sym, "text": text, "wa_link": build_wa_me_link(text)}


@app.get("/api/stocks/search")
def search_nse_stocks(q: str = "", limit: int = 12) -> Dict[str, Any]:
    """Search ALL NSE stocks/ETFs by ticker, company name, partial match, or typo similarity."""
    from difflib import SequenceMatcher
    import httpx
    from app.adapters.dhan_client import dhan_scrip_master

    query = q.strip()
    lim = max(1, min(limit, 25))
    if not query:
        popular = ["NIFTY50", "BANKNIFTY", "RELIANCE", "HDFCBANK", "ICICIBANK", "TCS", "INFY", "SBIN", "LT", "GOLDBEES", "TMPV", "TATASTEEL"]
        return {
            "query": "",
            "results": [
                {
                    "symbol": sym,
                    "name": UNIVERSE_BY_SYMBOL[sym].name,
                    "sector": UNIVERSE_BY_SYMBOL[sym].sector,
                    "exchange_segment": "IDX_I" if sym in ("NIFTY50", "BANKNIFTY") else "NSE_EQ",
                    "in_universe": True,
                    "source": "universe",
                }
                for sym in popular
                if sym in UNIVERSE_BY_SYMBOL
            ],
        }

    qu = query.upper()
    results: List[Dict[str, Any]] = []
    seen = set()

    # 1. Search 27 built-in universe symbols first (ticker, name, sector, fuzzy)
    uni_scored: List[tuple[int, float, Dict[str, Any]]] = []
    for sym, spec in UNIVERSE_BY_SYMBOL.items():
        name_u = spec.name.upper()
        sec_u = spec.sector.upper()
        rank = 0
        sim = 0.0
        if sym == qu:
            rank, sim = 120, 1.0
        elif sym.startswith(qu):
            rank, sim = 105, len(qu) / max(len(sym), 1)
        elif name_u.startswith(qu) or f" {qu}" in name_u:
            rank, sim = 95, len(qu) / max(len(name_u), 1)
        elif qu in sym or qu in name_u or qu in sec_u:
            rank, sim = 80, 0.7
        elif len(qu) >= 3:
            r_s = SequenceMatcher(None, qu, sym).ratio()
            if r_s >= 0.62:
                rank, sim = 55, r_s
        if rank > 0:
            uni_scored.append((rank, sim, {
                "symbol": sym,
                "name": spec.name,
                "sector": spec.sector,
                "exchange_segment": "IDX_I" if sym in ("NIFTY50", "BANKNIFTY") else "NSE_EQ",
                "in_universe": True,
                "source": "universe",
            }))
    uni_scored.sort(key=lambda x: (-x[0], -x[1]))
    for _, _, item in uni_scored:
        results.append(item)
        seen.add(item["symbol"])

    # 2. Search 10,000+ NSE securities cached in Dhan scrip master (by symbol, company name, fuzzy)
    dhan_hits = dhan_scrip_master.search(query, limit=lim)
    for h in dhan_hits:
        s = h["symbol"]
        if s not in seen:
            results.append({**h, "in_universe": s in UNIVERSE_BY_SYMBOL})
            seen.add(s)
        if len(results) >= lim:
            break

    # 3. Free live Yahoo Finance search fallback for brand-new IPOs / renamed tickers / fuzzy names
    if len(results) < lim and len(query) >= 2:
        try:
            with httpx.Client(timeout=3.5, headers={"User-Agent": "Mozilla/5.0"}) as client:
                r = client.get(
                    "https://query2.finance.yahoo.com/v1/finance/search",
                    params={"q": query, "quotesCount": 12, "newsCount": 0},
                )
                if r.status_code == 200:
                    for qitem in (r.json().get("quotes") or []):
                        y_sym = str(qitem.get("symbol") or "").upper()
                        if not y_sym.endswith((".NS", ".BO")):
                            continue
                        clean_s = y_sym.rsplit(".", 1)[0]
                        if clean_s in seen:
                            continue
                        results.append({
                            "symbol": clean_s,
                            "name": qitem.get("longname") or qitem.get("shortname") or clean_s,
                            "exchange_segment": "NSE_EQ" if y_sym.endswith(".NS") else "BSE_EQ",
                            "in_universe": clean_s in UNIVERSE_BY_SYMBOL,
                            "source": "yahoo_search",
                        })
                        seen.add(clean_s)
                        if len(results) >= lim:
                            break
        except Exception:
            pass

    return {"query": query, "count": len(results[:lim]), "results": results[:lim]}


@app.get("/api/portfolio/institutional-lab")
def get_institutional_lab() -> Dict[str, Any]:
    from app.engine.institutional_lab import build_institutional_lab

    returns_df = state.data.get_returns()
    regime = detect_market_regime(returns_df, state.data.prices_df, state.data.india_vix)
    raw_positions = state.broker.get_positions(state.data.quotes)
    day_pnl = state.broker.get_day_pnl(state.data.quotes)
    risk, comp_var_map = compute_portfolio_risk_snapshot(
        positions=raw_positions,
        cash_inr=state.broker.cash_inr,
        realized_pnl_inr=state.broker.realized_pnl_inr,
        returns_df=returns_df,
        config=state.config,
        equity_curve=state.broker.equity_curve,
        day_pnl_inr=day_pnl,
    )
    positions = state.broker.get_positions(state.data.quotes, comp_var_map)
    stress = run_stress_tests(positions, risk.nav_inr)
    return build_institutional_lab(
        positions=positions,
        risk=risk,
        regime=regime,
        config=state.config,
        prices_df=state.data.prices_df,
        returns_df=returns_df,
        stress_results=stress,
    )


@app.get("/api/stock/{symbol}/360")
def get_stock_360(symbol: str) -> Dict[str, Any]:
    from app.engine.stock_360 import build_stock_360_analysis

    returns_df = state.data.get_returns()
    regime = detect_market_regime(returns_df, state.data.prices_df, state.data.india_vix)
    res = build_stock_360_analysis(
        symbol=symbol,
        ohlc_history=state.data.ohlc_history,
        regime=regime,
        config=state.config,
        fundamentals_provider=state.fundamentals,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", f"Could not analyze {symbol}"))
    return res


# --- Indicators, Fundamentals, MTF, Depth, Costs ---
@app.get("/api/indicators/{symbol}")
def get_symbol_indicators(symbol: str, tail: int = 90) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    df = state.data.ohlc_history.get(sym)
    if df is None:
        raise HTTPException(status_code=404, detail=f"No OHLC history for {sym}")
    try:
        return compute_full_indicators(df, sym, tail=max(25, min(tail, 250)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/fundamentals/{symbol}")
def get_symbol_fundamentals(symbol: str) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    return state.fundamentals.get_fundamentals(sym, allow_network=True)


@app.get("/api/macro/events")
def get_macro_events() -> Dict[str, Any]:
    return {"events": state.fundamentals.get_macro_events()}


@app.get("/api/mtf/{symbol}")
def get_symbol_mtf(symbol: str) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    df = state.data.ohlc_history.get(sym)
    intra = state.data.fetch_intraday_ohlc(sym, interval="15m", period="5d")
    bars = intra["bars"] if intra["source"].startswith("yfinance_intraday") else None
    return compute_mtf_confluence(sym, df, intraday_15m_bars=bars)


@app.get("/api/depth/{symbol}")
def get_symbol_depth(symbol: str) -> Dict[str, Any]:
    sym = symbol.upper()
    q = state.data.quotes.get(sym)
    if not q:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    return simulate_market_depth(sym, q.ltp, q.volume)


@app.get("/api/costs/preview")
def preview_indian_costs(
    symbol: str,
    side: Side = Side.BUY,
    quantity: int = 1,
    price: Optional[float] = None,
    include_dp: bool = True,
    market: str = "IN",
) -> Dict[str, Any]:
    sym = symbol.upper()
    spec = UNIVERSE_BY_SYMBOL.get(sym)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    q = state.data.quotes.get(sym)
    px = float(price if (price and price > 0) else (q.ltp if q else spec.base_price))
    buy_cost = calculate_indian_costs(spec.segment, Side.BUY, max(1, quantity), px, state.config.slippage_bps, include_dp_charge=include_dp, market=market)
    sell_cost = calculate_indian_costs(spec.segment, Side.SELL, max(1, quantity), px, state.config.slippage_bps, include_dp_charge=include_dp, market=market)
    active = buy_cost if side == Side.BUY else sell_cost
    return {
        "symbol": sym,
        "market": market.upper(),
        "segment": spec.segment.value,
        "price": round(px, 2),
        "quantity": max(1, quantity),
        "side_cost": active.model_dump(),
        "round_trip_total_inr": round(buy_cost.total_charges + sell_cost.total_charges, 2),
        "breakeven_move_pct": round(((buy_cost.total_charges + sell_cost.total_charges) / max(px * max(1, quantity), 1e-9)) * 100.0, 3),
    }


@app.get("/api/triggers/exits")
def get_exit_triggers() -> Dict[str, Any]:
    positions = state.broker.get_positions(state.data.quotes)
    exits = evaluate_exit_triggers(positions, state.data.ohlc_history)
    return {"count": len(exits), "triggers": exits}


@app.get("/api/global/preview")
def get_global_preview() -> Dict[str, Any]:
    return {"active_market": "IN", "preview_markets": ["US"], "symbols": GLOBAL_PREVIEW_UNIVERSE}


@app.get("/api/scanner/intraday")
def get_intraday_scanner() -> Dict[str, Any]:
    rows = run_intraday_scanner(
        prices_df=state.data.prices_df,
        ohlc_history=state.data.ohlc_history,
        quotes=state.data.quotes,
    )
    return {
        "timestamp_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "count": len(rows),
        "rows": rows,
    }


# --- Brokers & Safety ---
@app.get("/api/brokers")
def get_brokers() -> Dict[str, Any]:
    return {"brokers": list_all_brokers_status(), "safety": get_live_safety_config()}


@app.get("/api/brokers/safety")
def get_brokers_safety() -> Dict[str, Any]:
    return get_live_safety_config()


@app.post("/api/brokers/dry-run")
def dry_run_broker_order(req: DryRunOrderRequest) -> Dict[str, Any]:
    adapter = get_broker_adapter(req.broker_id)
    if not adapter:
        raise HTTPException(status_code=404, detail=f"Unknown live broker '{req.broker_id}'")
    sym = req.symbol.upper()
    spec = UNIVERSE_BY_SYMBOL.get(sym)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown symbol '{sym}'")
    px = float(req.price if (req.price and req.price > 0) else state.data.quotes[sym].ltp)
    return adapter.dry_run_order(sym, req.side, spec.segment, req.quantity, px)


@app.get("/api/brokers/{broker_id}/status")
def get_single_broker_status(broker_id: str) -> Dict[str, Any]:
    if broker_id.lower() == "paper":
        return {"id": "paper", "ok": True, "status": "ACTIVE", "message": "Paper execution engine active."}
    adapter = get_broker_adapter(broker_id)
    if not adapter:
        raise HTTPException(status_code=404, detail=f"Unknown broker adapter '{broker_id}'")
    return {"info": adapter.status_info(), "ping": adapter.ping()}


# --- DhanHQ v2 Integration ---
class DhanLtpRequest(BaseModel):
    symbols: List[str] = Field(default_factory=lambda: ["RELIANCE", "TCS", "TATASTEEL"])


@app.get("/api/dhan/status")
def get_dhan_status() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return {**dhan_client.get_status(), "safety": get_live_safety_config()}


@app.post("/api/dhan/sync-scrip-master")
def sync_dhan_scrip_master(force: bool = True) -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_scrip_master
    return dhan_scrip_master.sync(force=force)


@app.get("/api/dhan/lookup/{symbol}")
def lookup_dhan_symbol(symbol: str) -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_scrip_master
    info = dhan_scrip_master.lookup(symbol)
    if not info:
        return {"found": False, "symbol": symbol.upper(), "hint": "Sync Dhan scrip master first."}
    return {"found": True, "symbol": symbol.upper(), **info}


@app.get("/api/dhan/test-connection")
def test_dhan_connection() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.test_connection()


class DhanCredentialsRequest(BaseModel):
    client_id: Optional[str] = None
    access_token: str = Field(min_length=5)
    persist_env: bool = True


@app.post("/api/dhan/credentials")
def save_dhan_credentials(req: DhanCredentialsRequest) -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client, update_dhan_credentials
    save_res = update_dhan_credentials(
        client_id=req.client_id,
        access_token=req.access_token,
        persist_env=req.persist_env,
    )
    conn = dhan_client.test_connection()
    return {
        **save_res,
        "status": {**dhan_client.get_status(), "safety": get_live_safety_config()},
        "connection": conn,
    }


@app.get("/api/dhan/funds")
def get_dhan_funds() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_fund_limit()


@app.get("/api/dhan/holdings")
def get_dhan_holdings() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_holdings()


@app.get("/api/dhan/positions")
def get_dhan_positions() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_positions()


@app.get("/api/dhan/orders")
def get_dhan_orders() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_orders()


@app.get("/api/dhan/trades")
def get_dhan_trades() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_trades()


@app.get("/api/dhan/forever-orders")
def get_dhan_forever_orders() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_forever_orders()


@app.get("/api/dhan/profile")
def get_dhan_profile() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_profile()


@app.get("/api/dhan/summary")
def get_dhan_summary() -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_account_summary()


@app.post("/api/dhan/quotes/ltp")
def get_dhan_ltp(req: DhanLtpRequest) -> Dict[str, Any]:
    from app.adapters.dhan_client import dhan_client
    return dhan_client.get_ltp(req.symbols)


# --- Orders ---
@app.post("/api/orders")
def stage_order(req: StageOrderRequest) -> Dict[str, Any]:
    sym = req.symbol.upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    returns_df = state.data.get_returns()
    positions = state.broker.get_positions(state.data.quotes)
    risk, _ = compute_portfolio_risk_snapshot(
        positions,
        state.broker.cash_inr,
        state.broker.realized_pnl_inr,
        returns_df,
        state.config,
        state.broker.equity_curve,
        state.broker.get_day_pnl(state.data.quotes),
    )
    order = state.broker.stage_or_execute_order(
        symbol=sym,
        side=req.side,
        quantity=req.quantity,
        quotes=state.data.quotes,
        segment=req.segment,
        order_type=req.order_type,
        limit_price=req.limit_price,
        rationale=req.rationale,
        source_signal_id=req.source_signal_id,
        stop_loss=req.stop_loss,
        target=req.target,
        force_execute=req.execute_immediately,
        circuit_breaker_active=risk.circuit_breaker_triggered,
    )
    state.invalidate_dashboard_cache()
    return {"order": order.model_dump(), "dashboard": state.build_dashboard(force=True)}


@app.post("/api/orders/{order_id}/approve")
def approve_order(order_id: str) -> Dict[str, Any]:
    returns_df = state.data.get_returns()
    positions = state.broker.get_positions(state.data.quotes)
    risk, _ = compute_portfolio_risk_snapshot(
        positions,
        state.broker.cash_inr,
        state.broker.realized_pnl_inr,
        returns_df,
        state.config,
        state.broker.equity_curve,
        state.broker.get_day_pnl(state.data.quotes),
    )
    try:
        order = state.broker.approve_order(order_id, state.data.quotes, circuit_breaker_active=risk.circuit_breaker_triggered)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    state.invalidate_dashboard_cache()
    return {"order": order.model_dump(), "dashboard": state.build_dashboard(force=True)}


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str) -> Dict[str, Any]:
    try:
        order = state.broker.cancel_order(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    state.invalidate_dashboard_cache()
    return {"order": order.model_dump(), "dashboard": state.build_dashboard(force=True)}


# --- Options & IV Rank ---
@app.get("/api/options/iv-metrics")
def get_iv_metrics() -> Dict[str, Any]:
    return state.data.get_iv_metrics()


@app.get("/api/options/chain")
def get_option_chain(symbol: str = "NIFTY50", dte: int = 7) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    if sym not in UNIVERSE_BY_SYMBOL:
        raise HTTPException(status_code=404, detail=f"Symbol '{sym}' not in NSE universe. Try NIFTY50, BANKNIFTY, RELIANCE, HDFCBANK, TCS, INFY, etc.")
    spec = UNIVERSE_BY_SYMBOL[sym]
    q = state.data.quotes.get(sym)
    spot = float(q.ltp if q else spec.base_price)
    # Slightly higher base IV for individual equities vs broad index
    base_vix = state.data.india_vix if sym in ("NIFTY50", "BANKNIFTY") else max(state.data.india_vix * 1.35, 18.0)
    chain = build_option_chain_snapshot(
        symbol=sym,
        spot=spot,
        vix_pct=base_vix,
        days_to_expiry=max(1, min(dte, 90)),
        risk_free_rate=state.config.risk_free_rate,
        lot_size=max(1, spec.lot_size),
    )
    chain["iv_metrics"] = state.data.get_iv_metrics()
    return chain


@app.post("/api/options/payoff")
def get_option_payoff(req: PayoffRequest) -> Dict[str, Any]:
    sym = req.symbol.strip().upper()
    spec = UNIVERSE_BY_SYMBOL.get(sym) or UNIVERSE_BY_SYMBOL["NIFTY50"]
    q = state.data.quotes.get(spec.symbol)
    spot = float(q.ltp if q else spec.base_price)
    legs = [l.model_dump() for l in req.legs]
    return compute_strategy_payoff(spot=spot, legs=legs, lot_size=max(1, spec.lot_size))


# --- Optimizer & Backtesters ---
@app.post("/api/optimizer")
def run_optimizer(req: OptimizerRequest) -> Dict[str, Any]:
    symbols = req.symbols or TRADABLE_SYMBOLS
    returns_df = state.data.get_returns()
    try:
        return optimize_portfolio(
            returns_df=returns_df,
            symbols=symbols,
            method=req.method,
            risk_free_rate=state.config.risk_free_rate,
            max_weight=req.max_weight,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/backtest")
def execute_backtest(req: BacktestRequest) -> Dict[str, Any]:
    try:
        return run_backtest(
            prices_df=state.data.prices_df,
            strategy=req.strategy,
            initial_capital=state.config.initial_capital_inr,
            lookback=req.lookback,
            top_n=req.top_n,
            risk_free_rate=state.config.risk_free_rate,
            slippage_bps=state.config.slippage_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/backtest/7gate")
def execute_7gate_backtest(req: SevenGateBacktestRequest) -> Dict[str, Any]:
    sym = req.symbol.upper()
    spec = UNIVERSE_BY_SYMBOL.get(sym)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    ohlc = state.data.fetch_long_history(sym, period=req.period)
    try:
        return run_seven_gate_backtest(
            ohlc_df=ohlc,
            symbol=sym,
            segment=spec.segment,
            initial_capital=req.initial_capital_inr,
            risk_per_trade_pct=req.risk_per_trade_pct,
            min_gates=req.min_gates,
            slippage_bps=state.config.slippage_bps,
            include_dp_charge=req.include_dp_charge,
            market=req.market,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/settings")
def update_settings(new_config: RiskConfig) -> Dict[str, Any]:
    state.config = new_config
    state.broker.update_capital(new_config)
    state.invalidate_dashboard_cache()
    return {"config": state.config.model_dump(), "dashboard": state.build_dashboard(force=True)}


@app.post("/api/tick")
def trigger_tick() -> Dict[str, Any]:
    state.data.step_live_tick()
    state.broker.record_equity_point(state.data.quotes)
    state.invalidate_dashboard_cache()
    return {"timestamp_ist": datetime.now(IST).strftime("%H:%M:%S IST"), "india_vix": state.data.india_vix}


def _step_and_build_ws_payload() -> Dict[str, Any]:
    state.data.step_live_tick()
    state.broker.record_equity_point(state.data.quotes)
    state.invalidate_dashboard_cache()
    return state.build_dashboard(force=True)


@app.websocket("/ws/stream")
async def websocket_stream(ws: WebSocket) -> None:
    if is_pin_enabled():
        tok = ws.query_params.get("token", "")
        if not verify_session_token(tok):
            await ws.close(code=4401)
            return
    await ws.accept()
    try:
        while True:
            payload = await asyncio.to_thread(_step_and_build_ws_payload)
            await ws.send_json(payload)
            await asyncio.sleep(4.0)
    except WebSocketDisconnect:
        return
    except Exception:
        return


def _resolve_frontend_dist() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "frontend" / "dist"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


_FRONTEND_DIST = _resolve_frontend_dist()
if _FRONTEND_DIST.is_dir():
    _ASSETS_DIR = _FRONTEND_DIST / "assets"
    if _ASSETS_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = _FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
