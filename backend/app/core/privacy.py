"""Privacy helpers for local-first QUANT terminal (optional PIN lock, secret masking)."""

from __future__ import annotations

import hashlib
import os
from typing import Dict


def get_configured_pin() -> str:
    return os.getenv("QUANT_ACCESS_PIN", "").strip()


def is_pin_enabled() -> bool:
    return bool(get_configured_pin())


def verify_pin(candidate: str) -> bool:
    pin = get_configured_pin()
    if not pin:
        return True
    return hashlib.sha256(candidate.strip().encode("utf-8")).digest() == hashlib.sha256(
        pin.encode("utf-8")
    ).digest()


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
