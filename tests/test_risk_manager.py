"""Tests for the risk manager -- the most safety-critical component.

Run from the project root:  python -m pytest
"""
from datetime import time

from src.risk.risk_manager import RiskManager

SCHEDULE = {"trade_start": "09:20", "trade_end": "14:55", "square_off": "15:10"}
RISK = {
    "risk_per_trade_pct": 1.0,
    "max_daily_loss_pct": 3.0,
    "max_trades_per_day": 3,
    "max_deploy_pct": 100.0,
}


def make_rm(capital: float = 10000) -> RiskManager:
    return RiskManager(capital, RISK, SCHEDULE)


def test_position_sizing_respects_risk():
    # 1% of 10000 = 100 risk; stop distance 2 -> 50 shares; capital cap 100 -> min = 50
    d = make_rm().size_position(entry_price=100, stop_loss=98)
    assert d.approved and d.quantity == 50


def test_position_sizing_capital_cap():
    # Tiny stop distance => risk size is huge, but capital cap limits to 100 shares
    d = make_rm().size_position(entry_price=100, stop_loss=99.99)
    assert d.approved and d.quantity == 100


def test_invalid_stop_rejected():
    rm = make_rm()
    assert not rm.size_position(100, 100).approved   # stop == entry
    assert not rm.size_position(100, 101).approved   # stop above entry


def test_share_too_expensive_for_capital():
    # A 20000-rupee share cannot be bought with 10000 capital
    d = make_rm().size_position(entry_price=20000, stop_loss=19900)
    assert not d.approved


def test_daily_loss_halts_trading():
    rm = make_rm()
    rm.record_trade_result(-310)  # exceeds 3% of 10000 = 300
    assert rm.state.halted
    assert not rm.can_open_new_position(time(10, 0)).approved


def test_trading_window_and_square_off():
    rm = make_rm()
    assert rm.in_trading_window(time(10, 0))
    assert not rm.in_trading_window(time(9, 0))
    assert rm.past_square_off(time(15, 30))
    assert not rm.past_square_off(time(14, 0))


def test_max_trades_per_day():
    rm = make_rm()
    for _ in range(3):
        rm.record_trade_result(10)
    assert not rm.can_open_new_position(time(10, 0)).approved
