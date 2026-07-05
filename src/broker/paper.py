"""Paper (simulated) broker: real market data, simulated fills, zero real orders.

Wraps a read-only data source for prices and simulates order execution. The
``data_source`` is typically a connected ``AngelBroker`` (so paper trading uses
*real live prices*), or a delayed ``YFinanceData`` fallback when no credentials
are configured.
"""
from __future__ import annotations

import itertools

import pandas as pd

from src.broker.base import BrokerInterface, OrderResult
from src.utils.logger import get_logger

logger = get_logger("paper")
_order_seq = itertools.count(1)


class PaperBroker(BrokerInterface):
    def __init__(self, data_source: BrokerInterface, starting_capital: float):
        self._data = data_source
        self._cash = starting_capital

    @property
    def is_live(self) -> bool:
        return False

    def connect(self) -> bool:
        return self._data.connect()

    def get_ltp(self, symbol: str) -> float | None:
        return self._data.get_ltp(symbol)

    def get_candles(
        self, symbol: str, interval: str, lookback_minutes: int
    ) -> pd.DataFrame:
        return self._data.get_candles(symbol, interval, lookback_minutes)

    def place_order(
        self, symbol: str, side: str, quantity: int, product: str
    ) -> OrderResult:
        if quantity <= 0:
            return OrderResult(False, None, None, "Quantity must be positive.")
        price = self.get_ltp(symbol)
        if price is None:
            return OrderResult(False, None, None, "No price available to simulate a fill.")
        order_id = f"PAPER-{next(_order_seq)}"
        logger.info(
            "[PAPER] %s %d %s @ ~%.2f (id=%s)", side, quantity, symbol, price, order_id
        )
        return OrderResult(True, order_id, price, "Simulated fill.")

    def get_available_funds(self) -> float:
        return self._cash
