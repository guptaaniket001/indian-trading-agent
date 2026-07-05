"""Angel One SmartAPI live broker implementation.

NOTE: The SmartAPI SDK evolves over time. If a method signature changes,
the fix is isolated to this one file thanks to the BrokerInterface.
Always verify against the current docs: https://smartapi.angelbroking.com/docs
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from src.broker.base import BrokerInterface, OrderResult
from src.broker.instruments import InstrumentMaster
from src.config import Credentials
from src.utils.logger import get_logger

logger = get_logger("angel")


class AngelBroker(BrokerInterface):
    """Live broker. Set ``allow_orders=False`` to use it purely for market
    data / a live dry-run, where every order is blocked and logged."""

    def __init__(self, credentials: Credentials, allow_orders: bool):
        self._creds = credentials
        self._allow_orders = allow_orders
        self._smart = None
        self._instruments = InstrumentMaster()
        self._warned_symbols: set[str] = set()

    @property
    def is_live(self) -> bool:
        return True

    def _resolve_token(self, symbol: str) -> str | None:
        """Look up a symbol's token, warning once if it can't be found so a
        delisted/renamed/mistyped symbol never fails silently."""
        token = self._instruments.token(symbol)
        if not token and symbol not in self._warned_symbols:
            logger.warning(
                "Symbol '%s' not found in the NSE instrument list — it will be "
                "skipped. Check it is the current trading symbol in config.yaml.",
                symbol,
            )
            self._warned_symbols.add(symbol)
        return token

    def connect(self) -> bool:
        try:
            from SmartApi import SmartConnect
            import pyotp
        except ImportError as exc:
            logger.error(
                "smartapi-python / pyotp not installed. Run: pip install -r requirements.txt (%s)",
                exc,
            )
            return False

        if not self._creds.is_complete:
            logger.error("Angel One credentials are incomplete. Check your .env file.")
            return False

        try:
            self._smart = SmartConnect(api_key=self._creds.api_key)
            otp = pyotp.TOTP(self._creds.totp_secret).now()
            session = self._smart.generateSession(
                self._creds.client_code, self._creds.pin, otp
            )
            if not session or not session.get("status"):
                logger.error("Angel login failed: %s", session)
                return False
            self._instruments.load()
            logger.info("Connected to Angel One SmartAPI as %s.", self._creds.client_code)
            if not self._allow_orders:
                logger.warning(
                    "ORDER TRANSMISSION DISABLED (live dry-run). "
                    "No real orders will be sent until LIVE_TRADING_CONFIRMED=YES."
                )
            return True
        except Exception as exc:  # noqa: BLE001 - SDK raises broad exceptions
            logger.exception("Angel One connection error: %s", exc)
            return False

    def get_ltp(self, symbol: str) -> float | None:
        token = self._resolve_token(symbol)
        if not token or self._smart is None:
            return None
        try:
            tsym = self._instruments.trading_symbol(symbol)
            resp = self._smart.ltpData("NSE", tsym, token)
            return float(resp["data"]["ltp"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_ltp failed for %s: %s", symbol, exc)
            return None

    def get_candles(
        self, symbol: str, interval: str, lookback_minutes: int
    ) -> pd.DataFrame:
        token = self._resolve_token(symbol)
        if not token or self._smart is None:
            return pd.DataFrame()

        to_dt = datetime.now()
        from_dt = to_dt - timedelta(minutes=lookback_minutes)
        params = {
            "exchange": "NSE",
            "symboltoken": token,
            "interval": interval,
            "fromdate": from_dt.strftime("%Y-%m-%d %H:%M"),
            "todate": to_dt.strftime("%Y-%m-%d %H:%M"),
        }
        try:
            resp = self._smart.getCandleData(params)
            rows = resp.get("data") or []
            df = pd.DataFrame(
                rows, columns=["timestamp", "open", "high", "low", "close", "volume"]
            )
            if df.empty:
                return df
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            return df.set_index("timestamp").astype(float)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_candles failed for %s: %s", symbol, exc)
            return pd.DataFrame()

    def place_order(
        self, symbol: str, side: str, quantity: int, product: str
    ) -> OrderResult:
        if quantity <= 0:
            return OrderResult(False, None, None, "Quantity must be positive.")
        token = self._resolve_token(symbol)
        if not token or self._smart is None:
            return OrderResult(False, None, None, "Not connected / unknown symbol.")

        # Final safety gate: even the live broker refuses to transmit unless armed.
        if not self._allow_orders:
            logger.warning(
                "[BLOCKED] Live order suppressed (LIVE_TRADING_CONFIRMED not set): %s %d %s",
                side, quantity, symbol,
            )
            return OrderResult(False, None, None, "Live orders not confirmed.")

        params = {
            "variety": "NORMAL",
            "tradingsymbol": self._instruments.trading_symbol(symbol),
            "symboltoken": token,
            "transactiontype": side.upper(),
            "exchange": "NSE",
            "ordertype": "MARKET",
            "producttype": product,  # INTRADAY (MIS) / DELIVERY (CNC)
            "duration": "DAY",
            "price": "0",
            "squareoff": "0",
            "stoploss": "0",
            "quantity": str(int(quantity)),
        }
        try:
            resp = self._smart.placeOrder(params)
            if isinstance(resp, dict):
                order_id = str(
                    resp.get("data", {}).get("orderid") or resp.get("orderid") or resp
                )
            else:
                order_id = str(resp)
            logger.info("LIVE ORDER sent: %s %d %s -> id=%s", side, quantity, symbol, order_id)
            return OrderResult(True, order_id, self.get_ltp(symbol), "Order placed.")
        except Exception as exc:  # noqa: BLE001
            logger.exception("place_order failed: %s", exc)
            return OrderResult(False, None, None, str(exc))

    def get_available_funds(self) -> float:
        if self._smart is None:
            return 0.0
        try:
            resp = self._smart.rmsLimit()
            data = resp.get("data") or {}
            return float(data.get("availablecash") or data.get("net") or 0.0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_available_funds failed: %s", exc)
            return 0.0
