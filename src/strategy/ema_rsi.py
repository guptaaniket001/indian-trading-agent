"""EMA-crossover + RSI-filter intraday strategy with ATR-based stop/target.

Long-only and conservative by design. A BUY is generated only when:
  1. the fast EMA crosses *above* the slow EMA on the latest closed candle, and
  2. RSI confirms momentum (>= rsi_buy_min).

Stop-loss and target are sized to recent volatility (ATR), giving a fixed
reward:risk ratio. This is a sensible, well-understood template -- not a
guaranteed-profit system. Backtest and paper-trade it before going live.
"""
from __future__ import annotations

import pandas as pd

from src.strategy.base import Signal, Strategy
from src.strategy.indicators import atr, ema, rsi


class EmaRsiStrategy(Strategy):
    def __init__(self, params: dict):
        self.ema_fast = int(params.get("ema_fast", 9))
        self.ema_slow = int(params.get("ema_slow", 21))
        self.rsi_period = int(params.get("rsi_period", 14))
        self.rsi_buy_min = float(params.get("rsi_buy_min", 50))
        self.atr_period = int(params.get("atr_period", 14))
        self.atr_stop_mult = float(params.get("atr_stop_mult", 1.5))
        self.atr_target_mult = float(params.get("atr_target_mult", 3.0))

    def generate(self, candles: pd.DataFrame) -> Signal:
        min_len = max(self.ema_slow, self.rsi_period, self.atr_period) + 2
        if candles is None or len(candles) < min_len:
            return Signal("HOLD", 0.0, reason="Not enough data.")

        close = candles["close"]
        ema_fast = ema(close, self.ema_fast)
        ema_slow = ema(close, self.ema_slow)
        rsi_val = rsi(close, self.rsi_period)
        atr_val = atr(candles, self.atr_period)

        price = float(close.iloc[-1])
        a = float(atr_val.iloc[-1])

        crossed_up = (
            ema_fast.iloc[-2] <= ema_slow.iloc[-2]
            and ema_fast.iloc[-1] > ema_slow.iloc[-1]
        )
        rsi_ok = float(rsi_val.iloc[-1]) >= self.rsi_buy_min

        if crossed_up and rsi_ok and a > 0:
            return Signal(
                action="BUY",
                price=price,
                stop_loss=price - self.atr_stop_mult * a,
                target=price + self.atr_target_mult * a,
                reason=(
                    f"EMA{self.ema_fast}>EMA{self.ema_slow} cross, "
                    f"RSI={float(rsi_val.iloc[-1]):.0f}"
                ),
            )
        return Signal("HOLD", price, reason="No setup.")
