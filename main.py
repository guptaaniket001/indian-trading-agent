"""Entry point for the Indian intraday trading agent.

Usage:
    python main.py check                  Verify config + broker connectivity + show LTPs
    python main.py run                    Run today's session (paper or live, per config.yaml)
    python main.py backtest SBIN 30       Backtest a symbol over N days (uses yfinance data)

Start in paper mode. Read the README before going anywhere near live trading.
"""
from __future__ import annotations

import sys

from src.broker.angel import AngelBroker
from src.broker.groww import GrowwBroker
from src.broker.paper import PaperBroker
from src.broker.yfinance_data import YFinanceData
from src.config import Config, load_config
from src.engine.engine import TradingEngine
from src.risk.risk_manager import RiskManager
from src.strategy.ema_rsi import EmaRsiStrategy
from src.utils.logger import get_logger

logger = get_logger("main")

ARMED_BANNER = """
================================================================
  !!  LIVE TRADING ARMED -- REAL MONEY WILL BE USED  !!
  Capital at risk: Rs {capital:.0f}
  To stop: set LIVE_TRADING_CONFIRMED=NO in .env, or mode: paper
================================================================
"""

DRYRUN_BANNER = """
----------------------------------------------------------------
  mode: live, but LIVE_TRADING_CONFIRMED is not YES.
  This is a LIVE DRY-RUN: real prices, real signals, NO real orders.
  Flip LIVE_TRADING_CONFIRMED=YES in .env only when you're ready.
----------------------------------------------------------------
"""


def build_broker(cfg: Config):
    """Pick a broker matching the configured broker + mode.

    live  -> the selected live broker, able to transmit (gated by the
             confirmation flag).
    paper -> PaperBroker using the selected broker's real data when creds
             exist, else delayed yfinance data.
    """
    def live_factory(allow_orders: bool):
        if cfg.broker == "groww":
            return GrowwBroker(
                cfg.groww.api_token,
                cfg.groww.api_secret,
                product=cfg.risk.get("product", "INTRADAY"),
                allow_orders=allow_orders,
            )
        return AngelBroker(cfg.credentials, allow_orders=allow_orders)

    if cfg.is_live:
        return live_factory(cfg.orders_armed)

    if cfg.active_creds_complete:
        data_source = live_factory(False)
    else:
        logger.info(
            "No %s credentials found -> using delayed yfinance data for paper mode.",
            cfg.broker,
        )
        data_source = YFinanceData()
    return PaperBroker(data_source, cfg.capital)


def make_components(cfg: Config):
    strategy = EmaRsiStrategy(cfg.strategy)
    risk = RiskManager(cfg.capital, cfg.risk, cfg.schedule)
    broker = build_broker(cfg)
    return broker, strategy, risk


def cmd_check(cfg: Config) -> None:
    broker, _, _ = make_components(cfg)
    logger.info("Broker: %s | Mode: %s | Capital: %.2f", cfg.broker, cfg.mode, cfg.capital)
    if not broker.connect():
        logger.error("Connectivity check FAILED.")
        return
    for sym in cfg.watchlist:
        logger.info("LTP %-12s : %s", sym, broker.get_ltp(sym))
    logger.info("Funds available  : %s", broker.get_available_funds())
    logger.info("Check complete.")


def cmd_run(cfg: Config) -> None:
    if cfg.orders_armed:
        print(ARMED_BANNER.format(capital=cfg.capital))
    elif cfg.is_live:
        print(DRYRUN_BANNER)
    broker, strategy, risk = make_components(cfg)
    TradingEngine(cfg, broker, strategy, risk).run()


def cmd_backtest(cfg: Config, symbol: str, days: int) -> None:
    from src.backtest.backtester import run_backtest

    data = YFinanceData()
    interval = cfg.strategy.get("candle_interval", "FIVE_MINUTE")
    candles = data.get_candles(symbol, interval, lookback_minutes=days * 24 * 60)
    strategy = EmaRsiStrategy(cfg.strategy)
    risk = RiskManager(cfg.capital, cfg.risk, cfg.schedule)
    logger.info("Backtesting %s over ~%d days (%s candles)...", symbol, days, interval)
    run_backtest(candles, strategy, risk, cfg.capital)


def main() -> None:
    args = sys.argv[1:]
    cmd = args[0] if args else "check"
    cfg = load_config()

    if cmd == "check":
        cmd_check(cfg)
    elif cmd == "run":
        cmd_run(cfg)
    elif cmd == "backtest":
        symbol = args[1].upper() if len(args) > 1 else cfg.watchlist[0]
        days = int(args[2]) if len(args) > 2 else 30
        cmd_backtest(cfg, symbol, days)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
