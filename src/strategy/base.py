"""Strategy interface and the Signal type."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class Signal:
    action: str  # 'BUY', 'SELL', or 'HOLD'
    price: float  # reference price (last close)
    stop_loss: float | None = None
    target: float | None = None
    reason: str = ""


class Strategy(ABC):
    @abstractmethod
    def generate(self, candles: pd.DataFrame) -> Signal:
        """Inspect recent candles and return a trading Signal."""
