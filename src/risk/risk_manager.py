"""Risk manager: position sizing, daily-loss cap, trade limits, time windows.

This is the most safety-critical component. If anything here returns "no", the
engine must not trade. Defaults are deliberately conservative for small capital.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import time


@dataclass
class RiskState:
    realized_pnl: float = 0.0
    trades_today: int = 0
    halted: bool = False
    halt_reason: str = ""


@dataclass
class RiskDecision:
    approved: bool
    quantity: int = 0
    reason: str = ""


def _parse_time(value: str) -> time:
    hh, mm = str(value).split(":")
    return time(int(hh), int(mm))


class RiskManager:
    def __init__(self, capital: float, params: dict, schedule: dict):
        self.capital = capital
        self.risk_per_trade_pct = float(params.get("risk_per_trade_pct", 1.0))
        self.max_daily_loss_pct = float(params.get("max_daily_loss_pct", 3.0))
        self.max_trades_per_day = int(params.get("max_trades_per_day", 3))
        self.max_deploy_pct = float(params.get("max_deploy_pct", 100.0))
        self.trade_start = _parse_time(schedule.get("trade_start", "09:20"))
        self.trade_end = _parse_time(schedule.get("trade_end", "14:55"))
        self.square_off = _parse_time(schedule.get("square_off", "15:10"))
        self.state = RiskState()

    @property
    def max_daily_loss(self) -> float:
        return self.capital * self.max_daily_loss_pct / 100.0

    # -- bookkeeping -----------------------------------------------------
    def record_trade_result(self, pnl: float) -> None:
        self.state.realized_pnl += pnl
        self.state.trades_today += 1
        if self.state.realized_pnl <= -self.max_daily_loss:
            self.halt(f"Daily loss limit hit (PnL={self.state.realized_pnl:.2f}).")

    def halt(self, reason: str) -> None:
        self.state.halted = True
        self.state.halt_reason = reason

    # -- time windows ----------------------------------------------------
    def in_trading_window(self, now: time) -> bool:
        return self.trade_start <= now <= self.trade_end

    def past_square_off(self, now: time) -> bool:
        return now >= self.square_off

    # -- gates -----------------------------------------------------------
    def can_open_new_position(self, now: time) -> RiskDecision:
        if self.state.halted:
            return RiskDecision(False, reason=f"Halted: {self.state.halt_reason}")
        if not self.in_trading_window(now):
            return RiskDecision(False, reason="Outside trading window.")
        if self.state.trades_today >= self.max_trades_per_day:
            return RiskDecision(False, reason="Max trades for the day reached.")
        if self.state.realized_pnl <= -self.max_daily_loss:
            return RiskDecision(False, reason="Daily loss limit reached.")
        return RiskDecision(True, reason="OK")

    def size_position(self, entry_price: float, stop_loss: float) -> RiskDecision:
        """Quantity = min(risk-based size, capital-cap size)."""
        if entry_price <= 0 or stop_loss <= 0 or stop_loss >= entry_price:
            return RiskDecision(False, reason="Invalid entry/stop for sizing.")

        risk_amount = self.capital * self.risk_per_trade_pct / 100.0
        per_share_risk = entry_price - stop_loss
        qty_by_risk = math.floor(risk_amount / per_share_risk)

        max_notional = self.capital * self.max_deploy_pct / 100.0
        qty_by_capital = math.floor(max_notional / entry_price)

        qty = max(0, min(qty_by_risk, qty_by_capital))
        if qty <= 0:
            return RiskDecision(
                False,
                reason="Position size rounds to 0 (share price too high for this capital).",
            )
        return RiskDecision(True, quantity=qty, reason=f"qty={qty}")
