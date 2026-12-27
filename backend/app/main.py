"""FastAPI REST + WebSocket server for QUANT — Indian Market Quant Trading Terminal."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.adapters.free_data import FreeIndianMarketDataAdapter
from app.adapters.live_brokers import get_broker_adapter, list_all_brokers_status
from app.adapters.paper_broker import PaperBroker
from app.adapters.indian_costs import calculate_indian_costs
from app.core.alerts import AlertDispatcher, build_wa_me_link
from app.core.config import RiskConfig
from app.core.market_hours import get_indian_market_status
from app.core.privacy import get_privacy_status, verify_pin
from app.core.storage import QuantDatabase
from app.core.models import (
    AlertItem,
    OrderStatus,
    OrderType,
    Segment,
    Side,
)
from app.core.universe import GLOBAL_PREVIEW_UNIVERSE, TRADABLE_SYMBOLS, UNIVERSE_BY_SYMBOL
from app.engine.backtest import run_backtest
from app.engine.exit_triggers import evaluate_exit_triggers
from app.engine.greeks import build_option_chain_snapshot, compute_strategy_payoff
from app.engine.indicators import compute_full_indicators, simulate_market_depth
from app.engine.optimizer import optimize_portfolio
from app.engine.regime import detect_market_regime
from app.engine.risk import (
    compute_correlation_matrix,
    compute_portfolio_risk_snapshot,
    run_stress_tests,
)
from app.engine.scanner import run_intraday_scanner
from app.engine.signals import generate_signals


IST = timezone(timedelta(hours=5, minutes=30))


class TerminalState:
    """Holds live runtime state backed by durable SQLite persistence."""

    def __init__(self, db: Optional[QuantDatabase] = None) -> None:
        self.db = db or QuantDatabase()
        self.alert_dispatcher = AlertDispatcher()
        saved_cfg = self.db.load_config()
        self.config = saved_cfg or RiskConfig.from_env()
        if not saved_cfg:
            self.db.save_config(self.config)
        self.data = FreeIndianMarketDataAdapter(provider=self.config.data_provider)
        had_portfolio = self.db.has_portfolio()
        self.broker = PaperBroker(config=self.config, quotes=self.data.quotes, db=self.db)
        self.last_tick_at = datetime.now(IST).strftime("%H:%M:%S IST")
        if not had_portfolio:
            self._seed_pending_proposals()
        if self.db.get_stats()["counts"]["signal_journal"] == 0:
            self.snapshot_signals_to_journal(limit=5)

    def _seed_pending_proposals(self) -> None:
        """Stage top regime-aligned signals into the 1-click semi-automated queue on startup."""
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

    def build_dashboard(self) -> Dict[str, Any]:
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
            if sig.action == "STRONG_BUY":
                alerts.append(
                    AlertItem(
                        id=f"ALT-{sig.symbol}",
                        level="OPPORTUNITY",
                        title=f"Strong Buy Signal · {sig.symbol}",
                        message=f"Score {sig.composite_score:.0f}/100 | R:R {sig.risk_reward:.1f}x | Entry ₹{sig.entry:,.2f} | SL ₹{sig.stop_loss:,.2f}",
                        symbol=sig.symbol,
                    )
                )

        eq_series = [
            {"idx": i + 1, "nav_inr": round(val, 2)}
            for i, val in enumerate(self.broker.equity_curve[-60:])
        ]

        pending_orders = [o for o in self.broker.orders if o.status == OrderStatus.PENDING_APPROVAL]
        return {
            "timestamp_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "data_source": self.data.source_label,
            "mode": self.config.mode,
            "config": self.config.model_dump(),
            "regime": regime.model_dump(),
            "risk": risk.model_dump(),
            "positions": [p.model_dump() for p in positions],
            "quotes": {k: v.model_dump() for k, v in self.data.quotes.items()},
            "signals": [s.model_dump() for s in signals],
            "stress_tests": [st.model_dump() for st in stress],
            "correlation": corr,
            "equity_curve": eq_series,
            "pending_orders": [o.model_dump() for o in pending_orders],
            "orders": [o.model_dump() for o in self.broker.orders[:50]],
            "alerts": [a.model_dump() for a in alerts],
            "brokers": list_all_brokers_status(),
            "data_status": self.data.get_status(),
            "market_session": get_indian_market_status(),
            "storage": self.db.get_stats(),
            "signal_journal": self.db.load_signal_journal(limit=25),
            "alert_status": self.alert_dispatcher.get_status(),
            "alert_history": self.db.load_alert_history(limit=25),
        }


state = TerminalState()

app = FastAPI(
    title="QUANT — Indian Market Quant Trading Terminal",
    version="0.1.0",
    description="Aladdin-inspired institutional risk analytics, multi-factor signals, F&O Greeks, backtesting & paper execution for Indian markets.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "QUANT", "mode": state.config.mode, "time_ist": datetime.now(IST).isoformat()}


@app.get("/api/dashboard")
def get_dashboard() -> Dict[str, Any]:
    return state.build_dashboard()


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


@app.get("/api/data/status")
def get_data_status() -> Dict[str, Any]:
    return state.data.get_status()


@app.post("/api/data/refresh")
def refresh_market_data(period: str = "1y") -> Dict[str, Any]:
    status = state.data.refresh_live_data(period=period)
    state.snapshot_signals_to_journal(limit=5)
    return {"status": status, "dashboard": state.build_dashboard()}


@app.get("/api/storage/stats")
def get_storage_stats() -> Dict[str, Any]:
    return state.db.get_stats()


@app.get("/api/signals/journal")
def get_signal_journal(limit: int = 40) -> Dict[str, Any]:
    return {"entries": state.db.load_signal_journal(limit=max(1, min(limit, 200)))}


@app.post("/api/signals/journal/snapshot")
def snapshot_signal_journal(limit: int = 8) -> Dict[str, Any]:
    count = state.snapshot_signals_to_journal(limit=max(1, min(limit, 20)))
    return {"logged": count, "dashboard": state.build_dashboard()}


@app.post("/api/account/reset")
def reset_paper_account() -> Dict[str, Any]:
    state.broker.reset_account(state.data.quotes)
    state._seed_pending_proposals()
    return {"status": "reset", "dashboard": state.build_dashboard()}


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
    return {"fired_count": len(fired), "fired": fired, "dashboard": state.build_dashboard()}


@app.post("/api/alerts/test")
def send_test_alert() -> Dict[str, Any]:
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    title = "QUANT WhatsApp-First Test Alert (₹0 Stack)"
    msg = "WhatsApp trigger pipeline verified! Add WHATSAPP_NUMBERS + CALLMEBOT_API_KEY (free) in .env next to QUANT.exe for instant automatic delivery."
    delivery = state.alert_dispatcher.dispatch(title, msg, level="INFO")
    record = {
        "fired_at_ist": now_ist,
        "level": "INFO",
        "category": "WHATSAPP_TEST",
        "title": title,
        "message": msg,
        "symbol": None,
        "channels": ",".join(delivery["channels"]),
        "delivered_ok": delivery["delivered_ok"],
        "wa_link": delivery.get("wa_link"),
    }
    state.db.log_alert(record)
    return {"delivery": delivery, "record": record, "dashboard": state.build_dashboard()}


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


@app.get("/api/depth/{symbol}")
def get_symbol_depth(symbol: str) -> Dict[str, Any]:
    sym = symbol.upper()
    q = state.data.quotes.get(sym)
    if not q:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    return simulate_market_depth(sym, q.ltp, q.volume)


@app.get("/api/costs/preview")
def preview_indian_costs(symbol: str, side: Side = Side.BUY, quantity: int = 1, price: Optional[float] = None) -> Dict[str, Any]:
    sym = symbol.upper()
    spec = UNIVERSE_BY_SYMBOL.get(sym)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown symbol {sym}")
    q = state.data.quotes.get(sym)
    px = float(price if (price and price > 0) else (q.ltp if q else spec.base_price))
    buy_cost = calculate_indian_costs(spec.segment, Side.BUY, max(1, quantity), px, state.config.slippage_bps)
    sell_cost = calculate_indian_costs(spec.segment, Side.SELL, max(1, quantity), px, state.config.slippage_bps)
    active = buy_cost if side == Side.BUY else sell_cost
    return {
        "symbol": sym,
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


class PinVerifyRequest(BaseModel):
    pin: str = ""


@app.post("/api/privacy/verify-pin")
def verify_privacy_pin(req: PinVerifyRequest) -> Dict[str, Any]:
    return {"valid": verify_pin(req.pin), "status": get_privacy_status()}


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


@app.get("/api/brokers")
def get_brokers() -> Dict[str, Any]:
    return {"brokers": list_all_brokers_status()}


@app.get("/api/brokers/{broker_id}/status")
def get_single_broker_status(broker_id: str) -> Dict[str, Any]:
    if broker_id.lower() == "paper":
        return {"id": "paper", "ok": True, "status": "ACTIVE", "message": "Paper execution engine active."}
    adapter = get_broker_adapter(broker_id)
    if not adapter:
        raise HTTPException(status_code=404, detail=f"Unknown broker adapter '{broker_id}'")
    return {"info": adapter.status_info(), "ping": adapter.ping()}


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
    return {"order": order.model_dump()}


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
    return {"order": order.model_dump()}


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str) -> Dict[str, Any]:
    try:
        order = state.broker.cancel_order(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"order": order.model_dump()}


@app.get("/api/options/chain")
def get_option_chain(symbol: str = "NIFTY50", dte: int = 7) -> Dict[str, Any]:
    sym = symbol.upper()
    if sym not in ("NIFTY50", "BANKNIFTY"):
        sym = "NIFTY50"
    spec = UNIVERSE_BY_SYMBOL[sym]
    spot = state.data.quotes[sym].ltp
    return build_option_chain_snapshot(
        symbol=sym,
        spot=spot,
        vix_pct=state.data.india_vix,
        days_to_expiry=max(1, min(dte, 90)),
        risk_free_rate=state.config.risk_free_rate,
        lot_size=spec.lot_size,
    )


@app.post("/api/options/payoff")
def get_option_payoff(req: PayoffRequest) -> Dict[str, Any]:
    sym = req.symbol.upper() if req.symbol.upper() in ("NIFTY50", "BANKNIFTY") else "NIFTY50"
    spec = UNIVERSE_BY_SYMBOL[sym]
    spot = state.data.quotes[sym].ltp
    legs = [l.model_dump() for l in req.legs]
    return compute_strategy_payoff(spot=spot, legs=legs, lot_size=spec.lot_size)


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


@app.post("/api/settings")
def update_settings(new_config: RiskConfig) -> Dict[str, Any]:
    state.config = new_config
    state.broker.update_capital(new_config)
    return {"config": state.config.model_dump(), "dashboard": state.build_dashboard()}


@app.post("/api/tick")
def trigger_tick() -> Dict[str, Any]:
    state.data.step_live_tick()
    state.broker.record_equity_point(state.data.quotes)
    return {"timestamp_ist": datetime.now(IST).strftime("%H:%M:%S IST"), "india_vix": state.data.india_vix}


@app.websocket("/ws/stream")
async def websocket_stream(ws: WebSocket) -> None:
    await ws.accept()
    try:
        while True:
            state.data.step_live_tick()
            state.broker.record_equity_point(state.data.quotes)
            await ws.send_json(state.build_dashboard())
            await asyncio.sleep(2.5)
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
