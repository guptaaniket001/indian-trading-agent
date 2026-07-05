"""Delayed-data fallback (Yahoo Finance) for paper mode without Angel credentials
and as a historical source for backtests. Data is delayed and should never be
relied on for live decisions.
"""
from __future__ import annotations

import math

import pandas as pd

from src.broker.base import BrokerInterface, OrderResult
from src.utils.logger import get_logger

logger = get_logger("yfinance-data")

_INTERVAL_MINUTES = {
    "ONE_MINUTE": 1,
    "THREE_MINUTE": 2,  # yfinance has no 3m; use nearest
    "FIVE_MINUTE": 5,
    "TEN_MINUTE": 15,
    "FIFTEEN_MINUTE": 15,
    "THIRTY_MINUTE": 30,
    "ONE_HOUR": 60,
}
_YF_INTERVAL = {1: "1m", 2: "2m", 5: "5m", 15: "15m", 30: "30m", 60: "60m"}


def _flatten(df: pd.DataFrame) -> pd.DataFrame:
    """Recent yfinance returns MultiIndex columns; flatten to single level."""
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df


class YFinanceData(BrokerInterface):
    @property
    def is_live(self) -> bool:
        return False

    def connect(self) -> bool:
        try:
            import yfinance  # noqa: F401
            return True
        except ImportError:
            logger.error("yfinance not installed. Run: pip install yfinance")
            return False

    def get_ltp(self, symbol: str) -> float | None:
        import yfinance as yf
        try:
            df = _flatten(
                yf.download(
                    f"{symbol}.NS", period="1d", interval="1m",
                    progress=False, auto_adjust=False,
                )
            )
            if df.empty:
                return None
            return float(df["Close"].iloc[-1])
        except Exception as exc:  # noqa: BLE001
            logger.warning("yfinance get_ltp failed for %s: %s", symbol, exc)
            return None

    def get_candles(
        self, symbol: str, interval: str, lookback_minutes: int
    ) -> pd.DataFrame:
        import yfinance as yf
        minutes = _INTERVAL_MINUTES.get(interval, 5)
        yf_interval = _YF_INTERVAL.get(minutes, "5m")
        days = max(1, math.ceil(lookback_minutes / (60 * 24)))
        cap = 7 if minutes <= 1 else 60  # yfinance intraday history limits
        period = f"{min(days, cap)}d"
        try:
            df = _flatten(
                yf.download(
                    f"{symbol}.NS", period=period, interval=yf_interval,
                    progress=False, auto_adjust=False,
                )
            )
            if df.empty:
                return df
            df = df.rename(
                columns={
                    "Open": "open", "High": "high", "Low": "low",
                    "Close": "close", "Volume": "volume",
                }
            )
            return df[["open", "high", "low", "close", "volume"]].astype(float)
        except Exception as exc:  # noqa: BLE001
            logger.warning("yfinance get_candles failed for %s: %s", symbol, exc)
            return pd.DataFrame()

    def place_order(self, symbol, side, quantity, product) -> OrderResult:
        return OrderResult(False, None, None, "YFinance is data-only.")

    def get_available_funds(self) -> float:
        return 0.0
