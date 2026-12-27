"""Zero-dependency SQLite persistence layer for QUANT trade ledger, equity curve, config, and signal journal."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import RiskConfig
from app.core.market_hours import IST
from app.core.models import Order, Signal


import sys


def _default_db_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data" / "runtime" / "quant.db"
    return Path(__file__).resolve().parents[3] / "data" / "runtime" / "quant.db"


DEFAULT_DB_PATH = _default_db_path()


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class QuantDatabase:
    """Thread-safe lightweight SQLite repository for durable paper-trading state."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        env_path = os.getenv("QUANT_DB_PATH")
        self.path = Path(db_path or env_path or DEFAULT_DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS portfolio_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    cash_inr REAL NOT NULL,
                    realized_pnl_inr REAL NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS holdings (
                    symbol TEXT PRIMARY KEY,
                    qty INTEGER NOT NULL,
                    avg_price REAL NOT NULL,
                    stop_loss REAL,
                    target REAL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS equity_curve (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_utc TEXT NOT NULL,
                    nav_inr REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS signal_journal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    logged_at_ist TEXT NOT NULL,
                    regime_label TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    action TEXT NOT NULL,
                    composite_score REAL NOT NULL,
                    ltp REAL NOT NULL,
                    entry REAL NOT NULL,
                    stop_loss REAL NOT NULL,
                    target REAL NOT NULL,
                    risk_reward REAL NOT NULL,
                    confidence_pct REAL NOT NULL,
                    rationale TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fired_at_ist TEXT NOT NULL,
                    level TEXT NOT NULL,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    symbol TEXT,
                    channels TEXT NOT NULL,
                    delivered_ok INTEGER NOT NULL,
                    wa_link TEXT
                );
                """
            )
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(alert_history)").fetchall()]
            if "wa_link" not in cols:
                conn.execute("ALTER TABLE alert_history ADD COLUMN wa_link TEXT")

    # --- Settings ---
    def load_config(self) -> Optional[RiskConfig]:
        with self._connect() as conn:
            row = conn.execute("SELECT config_json FROM settings WHERE id = 1").fetchone()
            if not row:
                return None
            return RiskConfig.model_validate_json(row["config_json"])

    def save_config(self, config: RiskConfig) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (id, config_json, updated_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET config_json = excluded.config_json, updated_at = excluded.updated_at
                """,
                (config.model_dump_json(), _utc_iso()),
            )

    # --- Portfolio State & Holdings ---
    def has_portfolio(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM portfolio_state WHERE id = 1").fetchone()
            return row is not None

    def load_portfolio(self) -> Tuple[float, float, Dict[str, Dict[str, Optional[float] | int]]]:
        with self._connect() as conn:
            state_row = conn.execute("SELECT cash_inr, realized_pnl_inr FROM portfolio_state WHERE id = 1").fetchone()
            cash_inr = float(state_row["cash_inr"]) if state_row else 0.0
            realized = float(state_row["realized_pnl_inr"]) if state_row else 0.0
            holdings: Dict[str, Dict[str, Optional[float] | int]] = {}
            for r in conn.execute("SELECT symbol, qty, avg_price, stop_loss, target FROM holdings"):
                holdings[str(r["symbol"])] = {
                    "qty": int(r["qty"]),
                    "avg_price": float(r["avg_price"]),
                    "stop_loss": float(r["stop_loss"]) if r["stop_loss"] is not None else None,
                    "target": float(r["target"]) if r["target"] is not None else None,
                }
            return cash_inr, realized, holdings

    def save_portfolio(
        self,
        cash_inr: float,
        realized_pnl_inr: float,
        holdings: Dict[str, Dict[str, Optional[float] | int]],
    ) -> None:
        now = _utc_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO portfolio_state (id, cash_inr, realized_pnl_inr, updated_at)
                VALUES (1, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    cash_inr = excluded.cash_inr,
                    realized_pnl_inr = excluded.realized_pnl_inr,
                    updated_at = excluded.updated_at
                """,
                (float(cash_inr), float(realized_pnl_inr), now),
            )
            conn.execute("DELETE FROM holdings")
            for sym, h in holdings.items():
                qty = int(h.get("qty") or 0)
                if qty <= 0:
                    continue
                conn.execute(
                    """
                    INSERT INTO holdings (symbol, qty, avg_price, stop_loss, target, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sym,
                        qty,
                        float(h.get("avg_price") or 0.0),
                        float(h["stop_loss"]) if h.get("stop_loss") is not None else None,
                        float(h["target"]) if h.get("target") is not None else None,
                        now,
                    ),
                )

    # --- Orders ---
    def save_order(self, order: Order) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO orders (order_id, symbol, status, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (
                    order.order_id,
                    order.symbol,
                    order.status.value,
                    order.model_dump_json(),
                    order.created_at,
                    order.updated_at,
                ),
            )

    def load_orders(self, limit: int = 200) -> List[Order]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [Order.model_validate_json(r["payload_json"]) for r in rows]

    # --- Equity Curve ---
    def replace_equity_curve(self, values: List[float]) -> None:
        now = _utc_iso()
        with self._connect() as conn:
            conn.execute("DELETE FROM equity_curve")
            conn.executemany(
                "INSERT INTO equity_curve (timestamp_utc, nav_inr) VALUES (?, ?)",
                [(now, float(v)) for v in values],
            )

    def append_equity_point(self, nav_inr: float) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO equity_curve (timestamp_utc, nav_inr) VALUES (?, ?)",
                (_utc_iso(), float(nav_inr)),
            )

    def load_equity_curve(self, limit: int = 300) -> List[float]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT nav_inr FROM (SELECT id, nav_inr FROM equity_curve ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (limit,),
            ).fetchall()
            return [float(r["nav_inr"]) for r in rows]

    # --- Signal Journal ---
    def log_signals(self, signals: List[Signal], regime_label: str) -> int:
        if not signals:
            return 0
        ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        rows = [
            (
                ts,
                regime_label,
                s.symbol,
                s.action,
                float(s.composite_score),
                float(s.ltp),
                float(s.entry),
                float(s.stop_loss),
                float(s.target),
                float(s.risk_reward),
                float(s.confidence_pct),
                s.rationale,
            )
            for s in signals
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO signal_journal (
                    logged_at_ist, regime_label, symbol, action, composite_score,
                    ltp, entry, stop_loss, target, risk_reward, confidence_pct, rationale
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        return len(rows)

    def load_signal_journal(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM signal_journal ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Alert History ---
    def log_alert(self, record: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO alert_history (
                    fired_at_ist, level, category, title, message, symbol, channels, delivered_ok, wa_link
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.get("fired_at_ist", "")),
                    str(record.get("level", "INFO")),
                    str(record.get("category", "SYSTEM")),
                    str(record.get("title", "")),
                    str(record.get("message", "")),
                    record.get("symbol"),
                    str(record.get("channels", "in_app")),
                    1 if record.get("delivered_ok", True) else 0,
                    record.get("wa_link"),
                ),
            )

    def load_alert_history(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM alert_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["delivered_ok"] = bool(d["delivered_ok"])
                result.append(d)
            return result

    # --- Maintenance & Stats ---
    def clear_trading_tables(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM portfolio_state;
                DELETE FROM holdings;
                DELETE FROM orders;
                DELETE FROM equity_curve;
                """
            )

    def get_stats(self) -> Dict[str, Any]:
        with self._connect() as conn:
            counts = {
                "holdings": int(conn.execute("SELECT COUNT(*) FROM holdings").fetchone()[0]),
                "orders": int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]),
                "equity_points": int(conn.execute("SELECT COUNT(*) FROM equity_curve").fetchone()[0]),
                "signal_journal": int(conn.execute("SELECT COUNT(*) FROM signal_journal").fetchone()[0]),
                "alerts": int(conn.execute("SELECT COUNT(*) FROM alert_history").fetchone()[0]),
            }
        size_kb = round(self.path.stat().st_size / 1024.0, 1) if self.path.exists() else 0.0
        return {
            "engine": "SQLite (WAL)",
            "db_file": str(self.path.name),
            "size_kb": size_kb,
            "counts": counts,
        }
