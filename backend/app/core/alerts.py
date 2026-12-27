"""Zero-cost Alerts & Triggers dispatcher (Telegram Bot API, Discord Webhook, Generic/ntfy.sh, SQLite log).

100% free — no paid SMS, email SaaS, or third-party notification plans required.
All credentials are read strictly from environment variables and never logged or returned.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from app.core.market_hours import IST
from app.core.models import RiskSnapshot, Signal


class AlertDispatcher:
    """Evaluates risk & signal triggers and dispatches deduplicated alerts to free channels."""

    def __init__(self) -> None:
        self.min_signal_score: float = float(os.getenv("ALERT_MIN_SCORE", "72.0"))
        self.cooldown_minutes: int = int(os.getenv("ALERT_COOLDOWN_MINUTES", "30"))
        self._last_sent: Dict[str, float] = {}

    def _telegram_configured(self) -> bool:
        return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip())

    def _discord_configured(self) -> bool:
        return bool(os.getenv("DISCORD_WEBHOOK_URL", "").strip())

    def _webhook_configured(self) -> bool:
        return bool(os.getenv("ALERT_WEBHOOK_URL", "").strip())

    def get_status(self) -> Dict[str, Any]:
        return {
            "cost": "₹0 / month",
            "min_signal_score": self.min_signal_score,
            "cooldown_minutes": self.cooldown_minutes,
            "channels": [
                {
                    "id": "in_app",
                    "name": "In-App + SQLite Log",
                    "configured": True,
                    "cost": "Free (local)",
                    "env_vars": "None required",
                },
                {
                    "id": "telegram",
                    "name": "Telegram Bot API",
                    "configured": self._telegram_configured(),
                    "cost": "Free forever",
                    "env_vars": "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID",
                },
                {
                    "id": "discord",
                    "name": "Discord Webhook",
                    "configured": self._discord_configured(),
                    "cost": "Free forever",
                    "env_vars": "DISCORD_WEBHOOK_URL",
                },
                {
                    "id": "webhook",
                    "name": "Generic Webhook / ntfy.sh",
                    "configured": self._webhook_configured(),
                    "cost": "Free forever",
                    "env_vars": "ALERT_WEBHOOK_URL",
                },
            ],
        }

    def _is_on_cooldown(self, key: str) -> bool:
        last = self._last_sent.get(key)
        if last is None:
            return False
        return (time.time() - last) < (self.cooldown_minutes * 60)

    def _mark_sent(self, key: str) -> None:
        self._last_sent[key] = time.time()

    def dispatch(self, title: str, message: str, level: str = "INFO") -> Dict[str, Any]:
        """Send alert text to all configured zero-cost external channels; always succeeds locally."""
        formatted = f"[QUANT · {level}] {title}\n{message}"
        channels_used: List[str] = ["in_app"]
        errors: List[str] = []

        if self._telegram_configured():
            token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
            try:
                with httpx.Client(timeout=8.0) as client:
                    resp = client.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json={"chat_id": chat_id, "text": formatted},
                    )
                if resp.status_code < 400:
                    channels_used.append("telegram")
                else:
                    errors.append(f"telegram:{resp.status_code}")
            except Exception as exc:
                errors.append(f"telegram:{type(exc).__name__}")

        if self._discord_configured():
            url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
            try:
                with httpx.Client(timeout=8.0) as client:
                    resp = client.post(url, json={"content": formatted})
                if resp.status_code < 400:
                    channels_used.append("discord")
                else:
                    errors.append(f"discord:{resp.status_code}")
            except Exception as exc:
                errors.append(f"discord:{type(exc).__name__}")

        if self._webhook_configured():
            url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
            try:
                with httpx.Client(timeout=8.0) as client:
                    if "ntfy.sh" in url:
                        resp = client.post(url, content=formatted.encode("utf-8"), headers={"Title": f"QUANT {level}"})
                    else:
                        resp = client.post(
                            url,
                            json={"title": title, "message": message, "level": level, "app": "QUANT"},
                        )
                if resp.status_code < 400:
                    channels_used.append("webhook")
                else:
                    errors.append(f"webhook:{resp.status_code}")
            except Exception as exc:
                errors.append(f"webhook:{type(exc).__name__}")

        return {
            "channels": channels_used,
            "delivered_ok": len(errors) == 0,
            "errors": errors,
        }

    def evaluate_triggers(
        self,
        risk: RiskSnapshot,
        signals: List[Signal],
        force: bool = False,
    ) -> List[Dict[str, Any]]:
        """Inspect live risk snapshot and signals, returning newly triggered alert records."""
        fired: List[Dict[str, Any]] = []
        now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

        # 1. Risk limit alerts
        for msg in risk.alerts:
            level = "CRITICAL" if "CRITICAL" in msg else "WARNING"
            key = f"risk:{msg[:60]}"
            if not force and self._is_on_cooldown(key):
                continue
            title = "Portfolio Risk Limit Alert"
            delivery = self.dispatch(title, msg, level=level)
            self._mark_sent(key)
            fired.append(
                {
                    "fired_at_ist": now_ist,
                    "level": level,
                    "category": "RISK",
                    "title": title,
                    "message": msg,
                    "symbol": None,
                    "channels": ",".join(delivery["channels"]),
                    "delivered_ok": delivery["delivered_ok"],
                }
            )

        # 2. High-conviction alpha signals
        for sig in signals:
            if sig.action not in ("STRONG_BUY", "BUY") or sig.composite_score < self.min_signal_score:
                continue
            key = f"sig:{sig.symbol}:{sig.action}"
            if not force and self._is_on_cooldown(key):
                continue
            title = f"{sig.action} · {sig.symbol} (Score {sig.composite_score:.1f})"
            msg = (
                f"Entry ₹{sig.entry:,.2f} | SL ₹{sig.stop_loss:,.2f} | Target ₹{sig.target:,.2f} | "
                f"R:R {sig.risk_reward:.2f}x | Qty {sig.suggested_qty} | RSI {sig.rsi_14:.1f}"
            )
            delivery = self.dispatch(title, msg, level="OPPORTUNITY")
            self._mark_sent(key)
            fired.append(
                {
                    "fired_at_ist": now_ist,
                    "level": "OPPORTUNITY",
                    "category": "SIGNAL",
                    "title": title,
                    "message": msg,
                    "symbol": sig.symbol,
                    "channels": ",".join(delivery["channels"]),
                    "delivered_ok": delivery["delivered_ok"],
                }
            )

        return fired
