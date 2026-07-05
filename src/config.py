"""Configuration loading, environment handling, and the live-trading safety gate."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str) -> str:
    """Read an env var, treating the .env.example placeholders as 'not set'.

    Placeholders look like ``your_api_key_here``. Returning ``""`` for them lets
    paper mode fall back to delayed data until real credentials are entered.
    """
    value = os.getenv(name, "").strip()
    low = value.lower()
    if not value or low.startswith("your_") or low.endswith("_here"):
        return ""
    return value


@dataclass
class Credentials:
    """Angel One SmartAPI credentials, loaded from .env (never hard-coded)."""

    api_key: str
    client_code: str
    pin: str
    totp_secret: str

    @property
    def is_complete(self) -> bool:
        return all([self.api_key, self.client_code, self.pin, self.totp_secret])


@dataclass
class GrowwCredentials:
    """Groww trading API credentials (TOTP flow), loaded from .env."""

    api_token: str
    api_secret: str

    @property
    def is_complete(self) -> bool:
        return all([self.api_token, self.api_secret])


@dataclass
class Config:
    raw: dict[str, Any]
    mode: str
    broker: str
    capital: float
    live_confirmed: bool
    credentials: Credentials
    groww: GrowwCredentials
    market: dict[str, Any] = field(default_factory=dict)
    watchlist: list[str] = field(default_factory=list)
    strategy: dict[str, Any] = field(default_factory=dict)
    risk: dict[str, Any] = field(default_factory=dict)
    schedule: dict[str, Any] = field(default_factory=dict)

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    @property
    def orders_armed(self) -> bool:
        """True only when real orders may actually be transmitted."""
        return self.is_live and self.live_confirmed

    @property
    def active_creds_complete(self) -> bool:
        """Whether the *selected* broker's credentials are fully provided."""
        return (
            self.groww.is_complete if self.broker == "groww"
            else self.credentials.is_complete
        )


def load_config(path: str | Path = ROOT / "config.yaml") -> Config:
    """Load config.yaml + .env into a validated Config object."""
    load_dotenv(ROOT / ".env")

    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    mode = str(raw.get("mode", "paper")).lower().strip()
    if mode not in {"paper", "live"}:
        raise ValueError(f"Invalid mode '{mode}' in config.yaml. Use 'paper' or 'live'.")

    broker = str(raw.get("broker", "groww")).lower().strip()
    if broker not in {"groww", "angel"}:
        raise ValueError(f"Invalid broker '{broker}' in config.yaml. Use 'groww' or 'angel'.")

    creds = Credentials(
        api_key=_env("ANGEL_API_KEY"),
        client_code=_env("ANGEL_CLIENT_CODE"),
        pin=_env("ANGEL_PIN"),
        totp_secret=_env("ANGEL_TOTP_SECRET"),
    )

    groww = GrowwCredentials(
        api_token=_env("GROWW_API_TOKEN"),
        api_secret=_env("GROWW_API_SECRET"),
    )

    live_confirmed = os.getenv("LIVE_TRADING_CONFIRMED", "NO").strip().upper() == "YES"

    cfg = Config(
        raw=raw,
        mode=mode,
        broker=broker,
        capital=float(raw.get("capital", 10000)),
        live_confirmed=live_confirmed,
        credentials=creds,
        groww=groww,
        market=raw.get("market", {}) or {},
        watchlist=[str(s).upper().strip() for s in (raw.get("watchlist") or [])],
        strategy=raw.get("strategy", {}) or {},
        risk=raw.get("risk", {}) or {},
        schedule=raw.get("schedule", {}) or {},
    )

    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    if not cfg.watchlist:
        raise ValueError("Watchlist is empty. Add at least one symbol in config.yaml.")
    if cfg.capital <= 0:
        raise ValueError("Capital must be a positive number.")

    # Live mode needs credentials to even connect. The *order* gate
    # (LIVE_TRADING_CONFIRMED) is enforced later at the broker so that a
    # live "dry-run" (connect + signals, orders blocked) is still possible.
    if cfg.is_live and not cfg.active_creds_complete:
        if cfg.broker == "groww":
            raise ValueError(
                "mode: live with broker: groww requires Groww credentials in .env "
                "(GROWW_API_TOKEN, GROWW_API_SECRET)."
            )
        raise ValueError(
            "mode: live with broker: angel requires all Angel One credentials in .env "
            "(ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET)."
        )
