"""Minimal event-driven backtester for the intraday strategy.

Walks historical candles bar-by-bar, applies the same strategy + risk sizing
used live, and reports realized PnL. A sanity check before risking money --
NOT a promise of future returns. Past performance never guarantees future
results, and this ignores slippage, partial fills, and most taxes/charges.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.risk.risk_manager import RiskManager
from src.strategy.base import Strategy
from src.utils.logger import get_logger

logger = get_logger("backtest")

# Rough round-trip cost assumption for intraday equity (brokerage + STT + GST +
# exchange + SEBI + stamp). Real costs vary by broker; tune to your own.
ROUND_TRIP_COST_PCT = 0.05


@dataclass
class BacktestResult:
    trades: int
    wins: int
    pnl: float
    returns_pct: float


def run_backtest(
    candles: pd.DataFrame, strategy: Strategy, risk: RiskManager, capital: float
) -> BacktestResult:
    if candles is None or candles.empty:
        logger.warning("No candles to backtest.")
        return BacktestResult(0, 0, 0.0, 0.0)

    position: dict | None = None
    trades = wins = 0
    pnl = 0.0
    warmup = 30

    for i in range(warmup, len(candles)):
        window = candles.iloc[: i + 1]
        price = float(window["close"].iloc[-1])

        if position is not None:
            if price <= position["stop"] or price >= position["target"]:
                gross = (price - position["entry"]) * position["qty"]
                cost = (price + position["entry"]) * position["qty"] * ROUND_TRIP_COST_PCT / 100.0
                trade_pnl = gross - cost
                pnl += trade_pnl
                trades += 1
                wins += 1 if trade_pnl > 0 else 0
                position = None
            continue

        signal = strategy.generate(window)
        if signal.action == "BUY":
            sizing = risk.size_position(signal.price, signal.stop_loss)
            if sizing.approved:
                position = {
                    "entry": price,
                    "qty": sizing.quantity,
                    "stop": signal.stop_loss,
                    "target": signal.target,
                }

    returns_pct = (pnl / capital) * 100.0 if capital else 0.0
    win_rate = (wins / trades * 100.0) if trades else 0.0
    logger.info(
        "Backtest result: trades=%d | win-rate=%.0f%% | net PnL=%.2f (%.2f%% of capital)",
        trades, win_rate, pnl, returns_pct,
    )
    return BacktestResult(trades, wins, pnl, returns_pct)
