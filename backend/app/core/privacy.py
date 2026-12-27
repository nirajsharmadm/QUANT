"""Privacy & local PIN-lock session token helpers (HMAC-SHA256, zero external deps)."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from typing import Dict


# Ephemeral per-process signing secret (invalidates tokens on restart)
_SESSION_SECRET = secrets.token_bytes(32)


def get_configured_pin() -> str:
    return os.getenv("QUANT_ACCESS_PIN", "").strip()


def is_pin_enabled() -> bool:
    return bool(get_configured_pin())


def verify_pin(candidate: str) -> bool:
    pin = get_configured_pin()
    if not pin:
        return True
    return hmac.compare_digest(
        hashlib.sha256(candidate.strip().encode("utf-8")).digest(),
        hashlib.sha256(pin.encode("utf-8")).digest(),
    )


def issue_session_token() -> str:
    pin = get_configured_pin()
    if not pin:
        return "open"
    payload = f"quant-ok:{pin[:2]}"
    return hmac.new(_SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_session_token(token: str) -> bool:
    if not is_pin_enabled():
        return True
    if not token:
        return False
    expected = issue_session_token()
    return hmac.compare_digest(token.strip(), expected)


def mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) <= 4:
        return "****"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def get_privacy_status() -> Dict[str, object]:
    return {
        "local_only_binding": True,
        "bind_host": "127.0.0.1",
        "pin_lock_enabled": is_pin_enabled(),
        "secrets_storage": "Local .env only (never committed to Git)",
        "database_storage": "Local SQLite file on your PC",
    }
