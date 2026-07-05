"""Groww trading API broker implementation (growwapi Python SDK).

Uses the TOTP auth flow (access token does not expire), which suits an
autonomous daily bot. Unlike Angel One, Groww identifies instruments by their
plain trading symbol (e.g. "SBIN"), so no instrument-token download is needed.

Set ``allow_orders=False`` to use it purely for market data / a live dry-run,
where every order is blocked and logged.

Docs: https://groww.in/trade-api/docs/python-sdk
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from src.broker.base import BrokerInterface, OrderResult
from src.utils.logger import get_logger

logger = get_logger("groww")

# Map our config interval names to Groww's interval_in_minutes (documented
# supported values: 1, 5, 10, 60, 240, 1440, 10080). Unsupported names fall
# back to the nearest sensible value.
_INTERVAL_MINUTES = {
    "ONE_MINUTE": 1,
    "THREE_MINUTE": 5,
    "FIVE_MINUTE": 5,
    "TEN_MINUTE": 10,
    "FIFTEEN_MINUTE": 15,
    "THIRTY_MINUTE": 30,
    "ONE_HOUR": 60,
}


class GrowwBroker(BrokerInterface):
    def __init__(self, api_token: str, api_secret: str, product: str, allow_orders: bool):
        self._api_token = api_token
        self._api_secret = api_secret
        self._product = product
        self._allow_orders = allow_orders
        self._groww = None

    @property
    def is_live(self) -> bool:
        return True

    def connect(self) -> bool:
        try:
            from growwapi import GrowwAPI
            import pyotp
        except ImportError as exc:
            logger.error(
                "growwapi / pyotp not installed. Run: pip install -r requirements.txt (%s)",
                exc,
            )
            return False

        if not (self._api_token and self._api_secret):
            logger.error("Groww credentials are incomplete. Check your .env file.")
            return False

        try:
            totp = pyotp.TOTP(self._api_secret).now()
            access_token = GrowwAPI.get_access_token(api_key=self._api_token, totp=totp)
            self._groww = GrowwAPI(access_token)
            logger.info("Connected to Groww trading API.")
            if not self._allow_orders:
                logger.warning(
                    "ORDER TRANSMISSION DISABLED (live dry-run). "
                    "No real orders will be sent until LIVE_TRADING_CONFIRMED=YES."
                )
            return True
        except Exception as exc:  # noqa: BLE001 - SDK raises broad exceptions
            logger.exception("Groww connection error: %s", exc)
            return False

    def _product_const(self):
        g = self._groww
        return g.PRODUCT_MIS if self._product.upper() in {"INTRADAY", "MIS"} else g.PRODUCT_CNC

    def get_ltp(self, symbol: str) -> float | None:
        if self._groww is None:
            return None
        key = f"NSE_{symbol.upper()}"
        try:
            resp = self._groww.get_ltp(
                segment=self._groww.SEGMENT_CASH,
                exchange_trading_symbols=key,
            )
            value = resp.get(key) if isinstance(resp, dict) else None
            return float(value) if value is not None else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_ltp failed for %s: %s", symbol, exc)
            return None

    def get_candles(
        self, symbol: str, interval: str, lookback_minutes: int
    ) -> pd.DataFrame:
        if self._groww is None:
            return pd.DataFrame()

        minutes = _INTERVAL_MINUTES.get(interval, 5)
        to_dt = datetime.now()
        from_dt = to_dt - timedelta(minutes=lookback_minutes)
        fmt = "%Y-%m-%d %H:%M:%S"
        try:
            resp = self._groww.get_historical_candle_data(
                trading_symbol=symbol.upper(),
                exchange=self._groww.EXCHANGE_NSE,
                segment=self._groww.SEGMENT_CASH,
                start_time=from_dt.strftime(fmt),
                end_time=to_dt.strftime(fmt),
                interval_in_minutes=minutes,
            )
            rows = (resp or {}).get("candles") or []
            if not rows:
                return pd.DataFrame()
            # Each candle: [epoch_seconds, open, high, low, close, volume]
            df = pd.DataFrame(
                rows, columns=["timestamp", "open", "high", "low", "close", "volume"]
            )
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
            return df.set_index("timestamp").astype(float)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_candles failed for %s: %s", symbol, exc)
            return pd.DataFrame()

    def place_order(
        self, symbol: str, side: str, quantity: int, product: str
    ) -> OrderResult:
        if quantity <= 0:
            return OrderResult(False, None, None, "Quantity must be positive.")
        if self._groww is None:
            return OrderResult(False, None, None, "Not connected.")

        # Final safety gate: even the live broker refuses to transmit unless armed.
        if not self._allow_orders:
            logger.warning(
                "[BLOCKED] Live order suppressed (LIVE_TRADING_CONFIRMED not set): %s %d %s",
                side, quantity, symbol,
            )
            return OrderResult(False, None, None, "Live orders not confirmed.")

        g = self._groww
        tx = g.TRANSACTION_TYPE_BUY if side.upper() == "BUY" else g.TRANSACTION_TYPE_SELL
        prod = g.PRODUCT_MIS if product.upper() in {"INTRADAY", "MIS"} else g.PRODUCT_CNC
        try:
            resp = g.place_order(
                trading_symbol=symbol.upper(),
                quantity=int(quantity),
                validity=g.VALIDITY_DAY,
                exchange=g.EXCHANGE_NSE,
                segment=g.SEGMENT_CASH,
                product=prod,
                order_type=g.ORDER_TYPE_MARKET,
                transaction_type=tx,
            )
            order_id = None
            if isinstance(resp, dict):
                order_id = (
                    resp.get("groww_order_id")
                    or resp.get("order_id")
                    or resp.get("orderid")
                )
            logger.info(
                "LIVE ORDER sent: %s %d %s -> id=%s", side, quantity, symbol, order_id
            )
            return OrderResult(True, str(order_id), self.get_ltp(symbol), "Order placed.")
        except Exception as exc:  # noqa: BLE001
            logger.exception("place_order failed: %s", exc)
            return OrderResult(False, None, None, str(exc))

    def get_available_funds(self) -> float:
        if self._groww is None:
            return 0.0
        try:
            m = self._groww.get_available_margin_details()
            if not isinstance(m, dict):
                return 0.0
            equity = m.get("equity_margin_details") or {}
            if self._product.upper() in {"INTRADAY", "MIS"}:
                bal = equity.get("mis_balance_available")
            else:
                bal = equity.get("cnc_balance_available")
            return float(bal if bal is not None else m.get("clear_cash") or 0.0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_available_funds failed: %s", exc)
            return 0.0
