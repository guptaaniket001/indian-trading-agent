"""NSE equity instrument-token lookup using Angel One's public scrip master.

Angel One identifies every instrument by a numeric ``symboltoken``. Orders and
historical-data calls need this token, so we download the daily master list
once and cache it locally.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from src.utils.logger import get_logger

logger = get_logger("instruments")

# Official daily instrument dump (per smartapi.angelone.in/docs/Instruments).
# The legacy .angelbroking.com host still works and is kept as a fallback.
SCRIP_MASTER_URLS = (
    "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json",
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
)
CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "cache"
CACHE_FILE = CACHE_DIR / "scrip_master.json"
CACHE_TTL_SECONDS = 24 * 3600


class InstrumentMaster:
    """Maps a bare NSE symbol (e.g. 'SBIN') to its '-EQ' token."""

    def __init__(self) -> None:
        self._by_symbol: dict[str, dict] = {}
        self._loaded = False

    def _download(self) -> list[dict]:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        if (
            CACHE_FILE.exists()
            and (time.time() - CACHE_FILE.stat().st_mtime) < CACHE_TTL_SECONDS
        ):
            with open(CACHE_FILE, "r", encoding="utf-8") as fh:
                return json.load(fh)

        logger.info("Downloading Angel One scrip master (once per day)...")
        last_exc: Exception | None = None
        for url in SCRIP_MASTER_URLS:
            try:
                resp = requests.get(url, timeout=60)
                resp.raise_for_status()
                data = resp.json()
                with open(CACHE_FILE, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                return data
            except Exception as exc:  # noqa: BLE001 - try the next mirror
                logger.warning("Scrip master download failed from %s: %s", url, exc)
                last_exc = exc
        raise RuntimeError("All scrip master URLs failed") from last_exc

    def load(self) -> None:
        if self._loaded:
            return
        try:
            data = self._download()
        except Exception as exc:  # noqa: BLE001 - network/JSON errors
            logger.error("Could not load scrip master: %s", exc)
            data = []
        for row in data:
            # The real dump uses exch_seg == "NSE"; the docs example shows
            # "nse_cm". Accept both so a format tweak can't silently break us.
            seg = str(row.get("exch_seg", "")).upper()
            if seg in {"NSE", "NSE_CM"} and str(row.get("symbol", "")).endswith("-EQ"):
                self._by_symbol[row["symbol"]] = row
        self._loaded = True
        logger.info("Loaded %d NSE equity instruments.", len(self._by_symbol))

    def token(self, symbol: str) -> str | None:
        self.load()
        row = self._by_symbol.get(self.trading_symbol(symbol))
        return row["token"] if row else None

    @staticmethod
    def trading_symbol(symbol: str) -> str:
        return f"{symbol.upper()}-EQ"
