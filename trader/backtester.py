"""
Replays the strategy against historical data, WITHOUT ever touching Alpaca.

Scoring goes through strategy.score_from_indicators(), the same function the
live path (score_from_close) uses, so tuning strategy.py shows up here too.

Realism (v3):
- A signal is scored on day i's close and FILLED at day i+1's Open (never at
  the close that produced it).
- Every buy and sell costs COST_BPS (5 bps = 0.05%).
- Indicators are computed once on the full series; day i just reads row i.

Simulates one symbol in isolation (all-in per BUY, all-out per SELL), matching
the "sleeve" idea in the live sizing. It does NOT model slippage beyond the
flat cost, partial fills, or portfolio-level risk limits.
"""
from __future__ import annotations
import pandas as pd

from .config import WATCHLIST
from .data_feed import get_historical_bars
from .strategy import compute_indicators, score_from_indicators
from .logging_setup import get_logger

log = get_logger(__name__)

COST_BPS = 5  # per trade, each side
_COST = COST_BPS / 10_000


def _max_drawdown_pct(equity: pd.Series) -> float:
    drawdown = equity / equity.cummax() - 1
    return round(drawdown.min() * 100, 1)


def backtest_symbol(symbol: str, starting_cash: float = 1000.0) -> dict:
    bars = get_historical_bars(symbol, period="2y")
    if bars.empty or len(bars) < 260:
        return {"symbol": symbol, "error": "insufficient data"}

    close, open_ = bars["Close"], bars["Open"]
    ind = compute_indicators(close)

    # Replay roughly the most recent year, starting once there's enough
    # history for the 200-day filter.
    start_idx = len(close) - 252 if len(close) > 462 else 210
    n = len(close)

    cash, shares, trades = starting_cash, 0.0, 0
    equity, invested = [], []

    for i in range(start_idx, n):
        # 1) Fill the order decided on yesterday's close at today's open.
        if i > start_idx:
            action = pending
            if action == "BUY" and shares == 0:
                shares = cash * (1 - _COST) / open_.iloc[i]
                cash, trades = 0.0, trades + 1
            elif action == "SELL" and shares > 0:
                cash = shares * open_.iloc[i] * (1 - _COST)
                shares, trades = 0.0, trades + 1

        # 2) Mark to market at the close, then score today's close for tomorrow.
        equity.append(cash + shares * close.iloc[i])
        invested.append(shares > 0)
        row = ind.iloc[i]
        pending, _, _ = score_from_indicators(
            row["price"], row["sma20"], row["sma50"], row["sma200"], row["rsi"]
        )

    strat = pd.Series(equity)

    # Buy & hold: same first-fill day as the strategy (open of start_idx+1),
    # one entry cost, valued at each close.
    bh_shares = starting_cash * (1 - _COST) / open_.iloc[start_idx + 1]
    bh = pd.Series(
        [starting_cash] + [bh_shares * c for c in close.iloc[start_idx + 1:]]
    )

    return {
        "symbol": symbol,
        "start": round(starting_cash, 2),
        "strategy_final": round(strat.iloc[-1], 2),
        "strategy_return_pct": round((strat.iloc[-1] / starting_cash - 1) * 100, 1),
        "buy_hold_final": round(bh.iloc[-1], 2),
        "buy_hold_return_pct": round((bh.iloc[-1] / starting_cash - 1) * 100, 1),
        "trades": trades,
        "days_invested_pct": round(sum(invested) / len(invested) * 100, 1),
        "strategy_max_dd_pct": _max_drawdown_pct(strat),
        "buy_hold_max_dd_pct": _max_drawdown_pct(bh),
    }


def run_backtest_report():
    results = [backtest_symbol(sym) for sym in WATCHLIST]
    df = pd.DataFrame(results)
    print(
        f"\n=== Backtest report v3 (~1y replay, fills at next open, "
        f"{COST_BPS} bps per trade) ==="
    )
    print(df.to_string(index=False))
    print(
        "\nReminder: no slippage beyond the flat cost, no partial fills. "
        "Treat this as a shape check on the strategy logic, not a "
        "performance guarantee."
    )
    return df


if __name__ == "__main__":
    run_backtest_report()
