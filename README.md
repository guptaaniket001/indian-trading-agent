# Indian Intraday Trading Agent

A Python-based **intraday trading agent for NSE equities** with broker
abstractions, paper/live execution modes, a rule-based EMA/RSI strategy, simple
backtesting, and explicit risk controls. The project is designed as a practical
systems-engineering exercise: market data adapters, broker interfaces, risk
gates, strategy execution, logging, configuration, and tests are separated so the
same flow can run in paper mode, live dry-run, or live trading.

Supported brokers:
- **Angel One SmartAPI**
- **Groww Trading API**
- **PaperBroker** for simulated execution
- **yfinance fallback** for delayed paper/backtest data

> ⚠️ **Read this first — honest expectations**
> - **No trading bot can guarantee profit.** This one can and will have losing
>   days. You can lose your entire allocated capital.
> - With ₹10,000, brokerage + STT + GST + other charges meaningfully eat into
>   intraday returns. Treat this as a **learning project**, not an income source.
> - You are responsible for SEBI/broker compliance for automated trading on your
>   own account.
> - **Start in paper mode. Backtest. Then do a live dry-run. Only then go live.**

---

## At a glance

| Area | Implementation |
|---|---|
| Market | Indian equities, NSE symbols |
| Strategy | EMA(9/21) crossover with RSI confirmation |
| Risk | Per-trade risk, daily loss cap, max trades/day, square-off window |
| Execution | Paper mode, live dry-run, and gated live mode |
| Brokers | Angel One SmartAPI, Groww Trading API, paper execution |
| Data | Broker candles/LTPs with yfinance fallback |
| Testing | Focused unit tests around the risk manager |
| Default capital | ₹10,000, configurable |

---

## What it does

- Watches a list of NSE stocks during market hours.
- On each poll it computes an **EMA(9/21) crossover + RSI filter** signal on
  5-minute candles.
- Sizes each position so you risk only ~1% of capital per trade, with an
  **ATR-based stop-loss and target** (≈2:1 reward:risk).
- Enforces hard limits: **max daily loss**, **max trades/day**, **trading-hours
  window**, and an **end-of-day square-off** (it never holds overnight).
- Logs everything to `logs/trading.log`.

## Safety model

Live trading is intentionally hard to enable. Real orders are sent only when both
conditions are true:

1. `config.yaml` has `mode: live`
2. `.env` has `LIVE_TRADING_CONFIRMED=YES`

If `mode: live` is set but `LIVE_TRADING_CONFIRMED` is not exactly `YES`, the
agent performs a **live dry-run**: it connects to the broker and uses real market
data, but order placement is blocked and logged.

The risk manager also applies:
- Position sizing based on stop distance and configured capital.
- Max daily loss halt.
- Max trades per day.
- Market-entry window and square-off timing.
- No overnight holding by design.

---

## Architecture

```mermaid
flowchart LR
      CLI[main.py CLI] --> CFG[Config loader]
      CFG --> BrokerFactory[Broker selection]
      BrokerFactory --> Angel[AngelBroker]
      BrokerFactory --> Groww[GrowwBroker]
      BrokerFactory --> Paper[PaperBroker]
      Paper --> Data[YFinance or broker data]
      CFG --> Strategy[EMA/RSI Strategy]
      CFG --> Risk[RiskManager]
      Strategy --> Engine[TradingEngine]
      Risk --> Engine
      Angel --> Engine
      Groww --> Engine
      Paper --> Engine
      Engine --> Logs[logs/trading.log]
```

Core design points:
- Broker adapters share a common interface.
- Paper mode and live mode use the same engine path.
- Risk checks sit before order execution.
- Strategy logic is isolated from broker connectivity.
- Backtesting reuses the same strategy and risk components where practical.

## Project layout

```
indian-trading-agent/
├── main.py                 # CLI: check / run / backtest
├── config.yaml             # all your settings (broker, mode, watchlist, risk, schedule)
├── .env.example            # template for secrets (copy to .env)
├── requirements.txt
└── src/
    ├── config.py           # config + safety-gate logic
    ├── broker/             # base interface, Groww, Angel One, paper, yfinance data
    ├── strategy/           # indicators + EMA/RSI strategy
    ├── risk/               # risk manager (the safety core)
    ├── engine/             # the daily trading loop
    └── backtest/           # simple backtester
```

---

## Setup

### 1. Install Python dependencies

> On **Windows on ARM**, use an **x64 build of Python** (it runs under emulation).
> Some dependencies (e.g. pandas <3) ship only x64 Windows wheels, so an ARM64
> Python would try to compile from source and fail.

```powershell
cd "indian-trading-agent"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Choose your broker and get credentials

Set `broker:` in `config.yaml` to either `groww` (default) or `angel`, then get
the matching credentials.

**Groww (default)** — requires an active Groww Trading API subscription (paid):
1. Open / log in to your **Groww** account.
2. Go to the **Groww API keys** page: <https://groww.in/trade-api/api-keys>.
3. Under the *Generate API key* dropdown, click **Generate TOTP token**, name it,
   and **copy the TOTP token and secret** (or scan the QR into an authenticator).
4. Copy `.env.example` to `.env` and fill in `GROWW_API_TOKEN`, `GROWW_API_SECRET`.

**Angel One** — free API:
1. Open a free **Angel One** account if you don't have one.
2. Go to <https://smartapi.angelbroking.com/> → **Create an App** (choose
   "Trading"). Note the **API Key**.
3. Enable **TOTP**: <https://smartapi.angelbroking.com/enable-totp>. Save the
   **TOTP secret** (the alphanumeric key, *not* the 6-digit code).
4. In `.env` fill in `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`,
   `ANGEL_TOTP_SECRET`.

```powershell
Copy-Item .env.example .env
notepad .env
```

> 🔒 `.env` is git-ignored. Never commit or share it.

### 3. Verify connectivity

```powershell
python main.py check
```

You should see live LTPs for your watchlist and your available funds.

---

## How to run (the safe path)

### Stage 1 — Paper trading (no real money)
`config.yaml` ships with `mode: paper`. With credentials set, paper mode uses
**real live prices** but simulates fills.

```powershell
python main.py run
```

Let it run during market hours (≈09:15–15:30 IST) for **several days** and read
`logs/trading.log`. Confirm the entries, stops, targets, and square-offs behave
as you expect.

### Stage 2 — Backtest
```powershell
python main.py backtest SBIN 30
```
Check the trade count, win-rate, and net PnL. Tune `config.yaml` (strategy and
risk values), then re-test. Be skeptical of great-looking results.

### Stage 3 — Live dry-run (real data, orders blocked)
Set `mode: live` in `config.yaml` but **leave `LIVE_TRADING_CONFIRMED=NO`**.
```powershell
python main.py run
```
The bot connects to your real account and shows exactly what it *would* trade —
but every order is **blocked and logged**. Watch this for a day or two.

### Stage 4 — Go live (real money) — only when you're ready
In `.env` set:
```
LIVE_TRADING_CONFIRMED=YES
```
Now `python main.py run` will transmit real orders. Start with the smallest
possible size and watch it closely.

> To stop trading at any time: press `Ctrl+C` (it squares off and exits), or set
> `LIVE_TRADING_CONFIRMED=NO` / `mode: paper`.

---

## Run it automatically every trading day (Windows Task Scheduler)

1. Create `run_agent.bat` in the project folder:
   ```bat
   @echo off
   cd /d "%~dp0"
   call .venv\Scripts\activate.bat
   python main.py run
   ```
2. Open **Task Scheduler** → **Create Task**.
3. **Trigger:** Weekly, Mon–Fri, at **09:15 IST**.
4. **Action:** Start a program → point to `run_agent.bat`.
5. Optionally add a "stop after 7 hours" condition. The bot also self-stops at
   the configured `square_off` time.

> Note: NSE holidays aren't auto-skipped; on a holiday the bot simply finds no
> data and trades nothing. You can add a holiday check later if you like.

---

## Configuration cheatsheet (`config.yaml`)

| Setting | Meaning |
|---|---|
| `broker` | Which broker to trade through: `groww` or `angel` |
| `mode` | `paper` (simulated) or `live` (real account) |
| `capital` | Rupees the bot may manage (10000) |
| `watchlist` | NSE symbols to trade (use liquid, affordable stocks) |
| `risk.risk_per_trade_pct` | Max % of capital risked per trade |
| `risk.max_daily_loss_pct` | Stop for the day after this loss |
| `risk.max_trades_per_day` | Hard cap on daily trades |
| `schedule.square_off` | Time to force-close all positions |

## Run the tests
```powershell
python -m pytest
```

## Useful commands

```powershell
# Verify broker/data connectivity and show LTPs
python main.py check

# Run the configured session: paper, live dry-run, or live
python main.py run

# Backtest one symbol over roughly 30 days
python main.py backtest SBIN 30

# Run safety-focused tests
python -m pytest
```

## Security notes

- Keep `.env` local. It is intentionally ignored by git.
- Commit only `.env.example` with placeholder values.
- Treat broker API keys, PINs, TOTP secrets, and generated access tokens as
   secrets.
- Use paper mode by default when changing strategy, risk, broker, or scheduling
   code.

---

## Disclaimer
This software is provided for **educational purposes only** and is **not
financial advice**. Trading in equities carries substantial risk of loss. You
alone are responsible for any trades placed and for complying with all
applicable laws and your broker's terms. The authors accept no liability for any
financial losses.
