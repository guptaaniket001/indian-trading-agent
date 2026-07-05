"""Intraday trading engine: the daily run loop that ties everything together.

Lifecycle each day:
  connect -> loop(manage open positions, scan for entries) -> square-off -> report
The same engine runs in paper and live mode; only the injected broker differs.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import datetime

from src.broker.base import BrokerInterface
from src.config import Config
from src.risk.risk_manager import RiskManager
from src.strategy.base import Signal, Strategy
from src.utils.logger import get_logger

logger = get_logger("engine")


@dataclass
class Position:
    symbol: str
    quantity: int
    entry_price: float
    stop_loss: float
    target: float
    side: str = "BUY"


class TradingEngine:
    def __init__(
        self,
        config: Config,
        broker: BrokerInterface,
        strategy: Strategy,
        risk: RiskManager,
    ):
        self.cfg = config
        self.broker = broker
        self.strategy = strategy
        self.risk = risk
        self.product = config.risk.get("product", "INTRADAY")
        self.interval = config.strategy.get("candle_interval", "FIVE_MINUTE")
        self.poll_seconds = int(config.schedule.get("poll_seconds", 60))
        self.lookback_minutes = 6 * 60  # ~ a full intraday session of candles
        self.positions: dict[str, Position] = {}

    # -- lifecycle -------------------------------------------------------
    def run(self) -> None:
        armed = self.broker.is_live and self.cfg.orders_armed
        mode = "LIVE (orders ARMED)" if armed else (
            "LIVE DRY-RUN (orders blocked)" if self.broker.is_live else "PAPER"
        )
        logger.info("=" * 64)
        logger.info("Starting %s session | capital=%.2f", mode, self.cfg.capital)
        logger.info("Watchlist: %s", ", ".join(self.cfg.watchlist))
        logger.info(
            "Limits -> max daily loss=%.2f | max trades=%d | risk/trade=%.1f%%",
            self.risk.max_daily_loss, self.risk.max_trades_per_day,
            self.risk.risk_per_trade_pct,
        )
        logger.info("=" * 64)

        if not self.broker.connect():
            logger.error("Broker connection failed. Aborting session.")
            return

        try:
            self._loop()
        except KeyboardInterrupt:
            logger.warning("Interrupted by user. Squaring off and exiting.")
        finally:
            self._square_off_all("session end")
            self._report()

    def _loop(self) -> None:
        while True:
            now = datetime.now().time()

            if self.risk.past_square_off(now):
                logger.info("Square-off time reached.")
                break
            if self.risk.state.halted:
                logger.warning("Trading halted: %s", self.risk.state.halt_reason)
                break

            self._manage_open_positions()

            if self.risk.can_open_new_position(now).approved:
                self._scan_for_entries()

            _time.sleep(self.poll_seconds)

    # -- position management --------------------------------------------
    def _manage_open_positions(self) -> None:
        for symbol in list(self.positions):
            pos = self.positions[symbol]
            ltp = self.broker.get_ltp(symbol)
            if ltp is None:
                continue
            if ltp <= pos.stop_loss:
                self._exit_position(symbol, ltp, "stop-loss")
            elif ltp >= pos.target:
                self._exit_position(symbol, ltp, "target")

    def _scan_for_entries(self) -> None:
        for symbol in self.cfg.watchlist:
            if symbol in self.positions:
                continue
            if not self.risk.can_open_new_position(datetime.now().time()).approved:
                return
            candles = self.broker.get_candles(
                symbol, self.interval, self.lookback_minutes
            )
            signal = self.strategy.generate(candles)
            if signal.action == "BUY":
                self._enter_position(symbol, signal)

    def _enter_position(self, symbol: str, signal: Signal) -> None:
        sizing = self.risk.size_position(signal.price, signal.stop_loss)
        if not sizing.approved:
            logger.info("Skip %s: %s", symbol, sizing.reason)
            return

        result = self.broker.place_order(symbol, "BUY", sizing.quantity, self.product)
        if not result.ok:
            logger.warning("Entry order rejected for %s: %s", symbol, result.message)
            return

        fill = result.avg_price or signal.price
        self.positions[symbol] = Position(
            symbol=symbol,
            quantity=sizing.quantity,
            entry_price=fill,
            stop_loss=signal.stop_loss,
            target=signal.target,
        )
        logger.info(
            "ENTER %s qty=%d @ %.2f | SL=%.2f TGT=%.2f | %s",
            symbol, sizing.quantity, fill, signal.stop_loss, signal.target, signal.reason,
        )

    def _exit_position(self, symbol: str, price: float, reason: str) -> None:
        pos = self.positions.get(symbol)
        if not pos:
            return
        result = self.broker.place_order(symbol, "SELL", pos.quantity, self.product)
        exit_price = result.avg_price or price
        pnl = (exit_price - pos.entry_price) * pos.quantity
        self.risk.record_trade_result(pnl)
        del self.positions[symbol]
        logger.info(
            "EXIT  %s qty=%d @ %.2f | reason=%s | trade PnL=%.2f | day PnL=%.2f",
            symbol, pos.quantity, exit_price, reason, pnl, self.risk.state.realized_pnl,
        )

    def _square_off_all(self, reason: str) -> None:
        for symbol in list(self.positions):
            ltp = self.broker.get_ltp(symbol) or self.positions[symbol].entry_price
            self._exit_position(symbol, ltp, f"square-off ({reason})")

    def _report(self) -> None:
        logger.info("-" * 64)
        logger.info(
            "Session done | trades=%d | realized PnL=%.2f",
            self.risk.state.trades_today, self.risk.state.realized_pnl,
        )
        logger.info("-" * 64)
