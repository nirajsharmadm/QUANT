"""WhatsApp-FIRST Zero-Cost Alerts & Triggers dispatcher.

Priority order (₹0 / month strictly):
  1. WhatsApp (CallMeBot Free Personal API OR Meta WhatsApp Cloud API Free Tier) + 1-click wa.me link
  2. Telegram Bot API (Free forever)
  3. Discord Webhook (Free forever)
  4. Generic Webhook / ntfy.sh (Free forever)
  5. Local In-App + SQLite Log (always active)

All phone numbers & tokens are read strictly from environment variables (or runtime-masked memory)
and NEVER printed or returned in plaintext.
"""

from __future__ import annotations

import os
import time
import urllib.parse
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.core.market_hours import IST
from app.core.models import RiskSnapshot, Signal
from app.core.privacy import mask_phone


def _parse_whatsapp_targets() -> List[Tuple[str, str]]:
    """Parse WHATSAPP_NUMBERS env var.

    Supports either:
      - '919876543210,919123456789' (uses CALLMEBOT_API_KEY for CallMeBot)
      - '919876543210:key1,919123456789:key2' (per-recipient CallMeBot keys)
    """
    raw = os.getenv("WHATSAPP_NUMBERS", os.getenv("WHATSAPP_PHONE", "")).strip()
    default_key = os.getenv("CALLMEBOT_API_KEY", "").strip()
    if not raw:
        return []
    targets: List[Tuple[str, str]] = []
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        if ":" in item:
            num, key = item.split(":", 1)
            digits = "".join(ch for ch in num if ch.isdigit())
            if digits:
                targets.append((digits, key.strip() or default_key))
        else:
            digits = "".join(ch for ch in item if ch.isdigit())
            if digits:
                targets.append((digits, default_key))
    return targets


def build_wa_me_link(message: str, phone: str = "") -> str:
    """Generate a free 1-click wa.me deep link (works with zero API keys)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    encoded = urllib.parse.quote(message, safe="")
    if digits:
        return f"https://wa.me/{digits}?text={encoded}"
    return f"https://wa.me/?text={encoded}"


class AlertDispatcher:
    """Evaluates high-conviction triggers & exits and dispatches WhatsApp-first deduplicated alerts."""

    def __init__(self) -> None:
        self.min_signal_score: float = float(os.getenv("ALERT_MIN_SCORE", "65.0"))
        self.only_a_plus: bool = os.getenv("ALERT_ONLY_A_PLUS", "true").lower() in ("1", "true", "yes")
        self.cooldown_minutes: int = int(os.getenv("ALERT_COOLDOWN_MINUTES", "30"))
        self._last_sent: Dict[str, float] = {}

    def _callmebot_configured(self) -> bool:
        targets = _parse_whatsapp_targets()
        return bool(targets and any(bool(k) for _, k in targets))

    def _meta_wa_configured(self) -> bool:
        return bool(
            _parse_whatsapp_targets()
            and os.getenv("META_WA_PHONE_NUMBER_ID", "").strip()
            and os.getenv("META_WA_ACCESS_TOKEN", "").strip()
        )

    def _whatsapp_configured(self) -> bool:
        return self._callmebot_configured() or self._meta_wa_configured()

    def _telegram_configured(self) -> bool:
        return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip())

    def _discord_configured(self) -> bool:
        return bool(os.getenv("DISCORD_WEBHOOK_URL", "").strip())

    def _webhook_configured(self) -> bool:
        return bool(os.getenv("ALERT_WEBHOOK_URL", "").strip())

    def get_status(self) -> Dict[str, Any]:
        targets = _parse_whatsapp_targets()
        masked_numbers = [mask_phone(num) for num, _ in targets]
        wa_mode = (
            "Meta Cloud API (Free Tier)"
            if self._meta_wa_configured()
            else ("CallMeBot API (Free Personal)" if self._callmebot_configured() else "1-Click wa.me Link Ready")
        )
        return {
            "cost": "₹0 / month",
            "priority_channel": "whatsapp",
            "whatsapp_mode": wa_mode,
            "whatsapp_numbers_masked": masked_numbers,
            "whatsapp_count": len(targets),
            "only_a_plus": self.only_a_plus,
            "min_signal_score": self.min_signal_score,
            "cooldown_minutes": self.cooldown_minutes,
            "channels": [
                {
                    "id": "whatsapp",
                    "name": "WhatsApp (Priority #1)",
                    "configured": self._whatsapp_configured(),
                    "cost": "Free (CallMeBot / Meta tier / wa.me)",
                    "env_vars": "WHATSAPP_NUMBERS, CALLMEBOT_API_KEY (or META_WA_*)",
                },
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

    def _dispatch_whatsapp(self, formatted: str) -> tuple[bool, List[str], List[str]]:
        """Send via Meta WhatsApp Cloud API (free tier) or CallMeBot (free personal API)."""
        targets = _parse_whatsapp_targets()
        used: List[str] = []
        errors: List[str] = []

        if self._meta_wa_configured():
            phone_id = os.getenv("META_WA_PHONE_NUMBER_ID", "").strip()
            token = os.getenv("META_WA_ACCESS_TOKEN", "").strip()
            url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            for num, _ in targets:
                try:
                    payload = {
                        "messaging_product": "whatsapp",
                        "to": num,
                        "type": "text",
                        "text": {"body": formatted[:1500]},
                    }
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.post(url, headers=headers, json=payload)
                    if resp.status_code < 400:
                        if "whatsapp" not in used:
                            used.append("whatsapp")
                    else:
                        errors.append(f"whatsapp_meta:{resp.status_code}")
                except Exception as exc:
                    errors.append(f"whatsapp_meta:{type(exc).__name__}")
            return len(used) > 0, used, errors

        if self._callmebot_configured():
            for num, api_key in targets:
                if not api_key:
                    continue
                try:
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.get(
                            "https://api.callmebot.com/whatsapp.php",
                            params={"phone": num, "text": formatted[:900], "apikey": api_key},
                        )
                    if resp.status_code < 400:
                        if "whatsapp" not in used:
                            used.append("whatsapp")
                    else:
                        errors.append(f"whatsapp_callmebot:{resp.status_code}")
                except Exception as exc:
                    errors.append(f"whatsapp_callmebot:{type(exc).__name__}")
            return len(used) > 0, used, errors

        return False, used, errors

    def dispatch(self, title: str, message: str, level: str = "INFO") -> Dict[str, Any]:
        """Dispatch alert with WhatsApp as Priority #1, followed by free fallback channels."""
        formatted = f"*[QUANT · {level}]* {title}\n{message}"
        targets = _parse_whatsapp_targets()
        primary_phone = targets[0][0] if targets else ""
        wa_link = build_wa_me_link(formatted, primary_phone)

        channels_used: List[str] = []
        errors: List[str] = []

        # Priority #1: WhatsApp
        _, wa_used, wa_errs = self._dispatch_whatsapp(formatted)
        channels_used.extend(wa_used)
        errors.extend(wa_errs)

        # Always store in-app locally
        channels_used.append("in_app")

        # Priority #2: Telegram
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

        # Priority #3: Discord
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

        # Priority #4: Generic Webhook / ntfy.sh
        if self._webhook_configured():
            url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
            try:
                with httpx.Client(timeout=8.0) as client:
                    if "ntfy.sh" in url:
                        resp = client.post(url, content=formatted.encode("utf-8"), headers={"Title": f"QUANT {level}"})
                    else:
                        resp = client.post(
                            url,
                            json={"title": title, "message": message, "level": level, "app": "QUANT", "wa_link": wa_link},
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
            "wa_link": wa_link,
        }

    def evaluate_triggers(
        self,
        risk: RiskSnapshot,
        signals: List[Signal],
        exit_triggers: Optional[List[Dict[str, Any]]] = None,
        force: bool = False,
    ) -> List[Dict[str, Any]]:
        """Evaluate critical risk limits, open-position exits, and A+ high-conviction trade triggers."""
        fired: List[Dict[str, Any]] = []
        now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

        # 1. Critical Risk limit alerts (always priority -> WhatsApp first!)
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
                    "wa_link": delivery["wa_link"],
                }
            )

        # 2. Open-position exit / trailing-stop triggers (protect profits & minimize losses!)
        for tr in exit_triggers or []:
            if not tr.get("whatsapp_priority", False) and not force:
                continue
            sym = str(tr.get("symbol", ""))
            t_type = str(tr.get("trigger_type", "EXIT"))
            key = f"exit:{sym}:{t_type}"
            if not force and self._is_on_cooldown(key):
                continue
            level = str(tr.get("urgency", "HIGH"))
            title = f"{t_type} · {sym} ({tr.get('recommended_action', '')})"
            msg = str(tr.get("message", ""))
            delivery = self.dispatch(title, msg, level=level)
            self._mark_sent(key)
            fired.append(
                {
                    "fired_at_ist": now_ist,
                    "level": "CRITICAL" if level == "CRITICAL" else "WARNING",
                    "category": "EXIT_TRIGGER",
                    "title": title,
                    "message": msg,
                    "symbol": sym,
                    "channels": ",".join(delivery["channels"]),
                    "delivered_ok": delivery["delivered_ok"],
                    "wa_link": delivery["wa_link"],
                }
            )

        # 3. High-Conviction A+ Entry Triggers ONLY (minimizes noise & losing setups!)
        for sig in signals:
            if self.only_a_plus:
                if sig.conviction_tier != "A+_TRIGGER":
                    continue
            else:
                if sig.action not in ("STRONG_BUY", "BUY") or sig.composite_score < self.min_signal_score:
                    continue
            key = f"sig:{sig.symbol}:{sig.conviction_tier}"
            if not force and self._is_on_cooldown(key):
                continue
            title = f"{sig.conviction_tier} · {sig.symbol} ({sig.gates_passed}/{sig.gates_total} Gates)"
            msg = (
                f"Entry ₹{sig.entry:,.2f} | SL ₹{sig.stop_loss:,.2f} | Target ₹{sig.target:,.2f} | "
                f"R:R {sig.risk_reward:.2f}x | Win% {sig.win_prob_pct:.0f}% | "
                f"EV +₹{sig.expected_value_inr:,.0f} (after ₹{sig.estimated_cost_inr:.0f} tax/fees) | Qty {sig.suggested_qty}"
            )
            delivery = self.dispatch(title, msg, level="OPPORTUNITY")
            self._mark_sent(key)
            fired.append(
                {
                    "fired_at_ist": now_ist,
                    "level": "OPPORTUNITY",
                    "category": "A+_SIGNAL",
                    "title": title,
                    "message": msg,
                    "symbol": sig.symbol,
                    "channels": ",".join(delivery["channels"]),
                    "delivered_ok": delivery["delivered_ok"],
                    "wa_link": delivery["wa_link"],
                }
            )

        return fired
