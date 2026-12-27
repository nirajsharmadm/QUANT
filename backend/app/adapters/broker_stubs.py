"""Backward-compatible re-export of live Indian broker status registry."""

from __future__ import annotations

from app.adapters.live_brokers import list_all_brokers_status

SUPPORTED_BROKERS = list_all_brokers_status()
