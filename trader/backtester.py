"""
Replays the strategy (via the SAME score_from_close() function main.py uses
live) against historical data, WITHOUT ever touching Alpaca.

v2: now shares its scoring logic with strategy.py instead of keeping its own
separate copy of the trend rules, so tuning strategy.py automatically shows
up here too. Simulates one symbol in isolation (all-in per BUY, all-out per
SELL) -- this tests "does the signal logic beat holding on this symbol", not
full portfolio-level risk management (that's risk_manager.py's job, tested
separately). Still does NOT model fees, slippage, or partial fills -- real
results will be worse than this shows.
"""
from __future__ import annotations
import pandas as pd

from .config import WATCHLIST
from .data_feed import get_historical_bars
from .strategy import score_from_close
from .logging_setup import get_logger

log = get_logger(__name__)


def backtest_symbol(symbol: str, starting_cash: float = 1000.0) -> dict:
    bars = get_historical_bars(symbol, period="2y")
    if bars.empty or len(bars) < 260:
        return {"symbol": symbol, "error": "insufficient data"}

    close = bars["Close"]
    cash = starting_cash
    shares = 0.0

    # Replay roughly the most recent year, day by day, using only data
    # available up to that day (no lookahead) -- start once there's enough
    # history for the 200-day filter.
    start_idx = len(close) - 252 if len(close) > 462 else 210
    equity_curve = []

    for i in range(start_idx, len(close)):
        window = close.iloc[: i + 1]
        action, score, _ = score_from_close(window)
        price = window.iloc[-1]

        if action == "BUY" and cash > 0:
            shares += cash / price
            cash = 0.0
        elif action == "SELL" and shares > 0:
            cash += shares * price
            shares = 0.0

        equity_curve.append(cash + shares * price)

    final_equity = equity_curve[-1] if equity_curve else starting_cash
    buy_hold_equity = starting_cash / close.iloc[start_idx] * close.iloc[-1]

    return {
        "symbol": symbol,
        "start": round(starting_cash, 2),
        "strategy_final": round(final_equity, 2),
        "strategy_return_pct": round((final_equity / starting_cash - 1) * 100, 1),
        "buy_hold_final": round(buy_hold_equity, 2),
        "buy_hold_return_pct": round((buy_hold_equity / starting_cash - 1) * 100, 1),
    }


def run_backtest_report():
    results = [backtest_symbol(sym) for sym in WATCHLIST]
    df = pd.DataFrame(results)
    print("\n=== Backtest report v2 (200d trend filter added, ~1y replay, no fees/slippage) ===")
    print(df.to_string(index=False))
    print(
        "\nReminder: still no fees/slippage/partial fills modeled. "
        "Treat this as a shape check on the strategy logic, not a "
        "performance guarantee."
    )
    return df


if __name__ == "__main__":
    run_backtest_report()
