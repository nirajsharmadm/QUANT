"""Abstract protocols for pluggable Indian market data & live broker adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List
import pandas as pd

from app.core.models import Order, Quote, Side, Segment


class MarketDataAdapter(ABC):
    """Unified interface for Yahoo Finance / NSE free data, calibrated sim, or live broker WebSockets."""

    @abstractmethod
    def get_history(self, symbols: List[str], days: int = 260) -> pd.DataFrame:
        """Return daily closing price DataFrame indexed by date."""

    @abstractmethod
    def get_quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        """Return latest quote snapshot for each symbol."""

    @abstractmethod
    def step_live_tick(self) -> Dict[str, Quote]:
        """Advance live feed by one tick and return updated quotes."""


class BrokerAdapter(ABC):
    """Unified interface for Paper Broker and live Indian brokers (Kite, Dhan, Angel One, Upstox, Fyers)."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Adapter identifier."""

    @abstractmethod
    def place_order(self, symbol: str, side: Side, segment: Segment, quantity: int, price: float, rationale: str = "") -> Order:
        """Place or stage an order through the adapter."""
