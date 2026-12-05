# Systematic Trader (starter scaffold)

A Python framework for systematic (rules-based) investing on Alpaca, built for Dimi.

**Stack decision:** Built directly on **alpaca-py** (Alpaca's official SDK) rather than a
heavyweight framework like QuantConnect Lean or NautilusTrader. Reasoning: NautilusTrader
has no built-in Alpaca adapter yet (open feature request as of Sept 2026), and Lean's core
engine is C#/.NET under a Python layer — unnecessary complexity for a personal, single-broker
system. alpaca-py gives you one client library that works identically for paper and live
trading (you just switch which API keys you use).

## Current status: PAPER TRADING (live mode exists but is locked)

This is wired to Alpaca's **paper trading** endpoint. No real orders will be placed until you
deliberately swap in live API keys — and you should not do that until you've watched this run
for a meaningful stretch of paper trading and are comfortable with what it's doing.

## How it fits together

```
data_feed.py     -> pulls prices/bars (and, for backtesting, historical data)
strategy.py       -> turns data into BUY / HOLD / SELL signals with a score
risk_manager.py   -> the guardrails: position size caps, sector caps, cash reserve rules.
                      This is where the COF/UNH concentration problem gets prevented
                      structurally instead of relying on remembering to check.
backtester.py     -> replays a strategy against historical data before it ever
                      touches real (or paper) orders
executor.py       -> talks to Alpaca's Trading API to check the account/positions
                      and submit orders that pass the risk manager's checks
main.py           -> runs one full cycle: fetch -> score -> risk-check -> execute -> log
scheduler.py      -> runs main.py on a repeating schedule during market hours
```

## Setup

1. Open a **separate** Alpaca account (not the same as Gotrade) at https://alpaca.markets —
   start with the free paper trading account, which needs no funding and no identity
   verification to begin testing.
2. Generate a **paper** API key/secret from the Alpaca dashboard.
3. `cp .env.example .env` and fill in `ALPACA_API_KEY` / `ALPACA_SECRET_KEY`. Leave
   `ALPACA_PAPER=true`.
4. `pip install -r requirements.txt`
5. Backtest first: `python -m trader.backtester` (uses synthetic/historical data, no API
   keys required).
6. Once you're comfortable with backtest results: `python -m trader.main` to run one live
   paper-trading cycle by hand, before turning on the scheduler.
7. Only after watching several manual runs: `python -m trader.scheduler` to let it run
   unattended against the paper account.

## What's intentionally NOT here yet

- A validated, profitable strategy. `strategy.py` ships with a simple starter (value +
  momentum scoring, extending the logic from your Buffett-style analyzer) that is a
  **template to replace/tune, not a finished trading edge.**
- Live-money execution. That's a separate, deliberate step after real paper-trading track
  record — not a config flag to flip casually.
- Tax/compliance reporting. Indonesian tax obligations on any profits are your responsibility
  regardless of what this program does.

This is engineering scaffolding, not financial advice, and not a guarantee this strategy
makes money. Treat the paper-trading phase as the real test.

Live (real-money) trading is blocked unless both `ALPACA_PAPER=false` and a confirmation
variable are set. See `deploy/LIVE.md` for the required checklist before enabling it.
