"""Abstract broker interface shared by the paper and live implementations.

A single interface is the core safety feature of this project: the trading
engine runs *identical* code in paper and live mode. Behaviour you validate
with simulated money is exactly what later runs with real money.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class OrderResult:
    ok: bool
    order_id: str | None
    avg_price: float | None
    message: str = ""


class BrokerInterface(ABC):
    @abstractmethod
    def connect(self) -> bool:
        """Establish a session. Returns True on success."""

    @abstractmethod
    def get_ltp(self, symbol: str) -> float | None:
        """Last traded price for an NSE equity symbol (e.g. 'SBIN')."""

    @abstractmethod
    def get_candles(
        self, symbol: str, interval: str, lookback_minutes: int
    ) -> pd.DataFrame:
        """OHLCV candles indexed by timestamp with columns
        open/high/low/close/volume."""

    @abstractmethod
    def place_order(
        self, symbol: str, side: str, quantity: int, product: str
    ) -> OrderResult:
        """Place a market order. ``side`` is 'BUY' or 'SELL'."""

    @abstractmethod
    def get_available_funds(self) -> float:
        """Cash available to trade, in rupees."""

    @property
    @abstractmethod
    def is_live(self) -> bool:
        """True if this broker can place real orders against a real account."""
