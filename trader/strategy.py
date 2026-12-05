"""
Signal generation: turns price history into a BUY / HOLD / SELL call with a
numeric score, per symbol.

v2: added a 200-day long-term trend filter. The v1 logic sold out of ANY dip
below the 50-day average, which whipsawed out of healthy pullbacks inside
longer uptrends -- that's what caused it to badly underperform buy-and-hold
on NVDA/TSM/QQQ/SPY/UNH in the first backtest (Sept 2026). Now: a dip below
the 50-day while still above the 200-day is treated as a pullback to hold
through, not a sell signal. Only a break below BOTH counts as a real trend
reversal.

Still a template to keep tuning, not a validated edge -- re-backtest after
any further changes.
"""
from __future__ import annotations
from dataclasses import dataclass
import pandas as pd

from .data_feed import get_historical_bars
from .logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class Signal:
    symbol: str
    action: str      # "BUY" | "SELL" | "HOLD"
    score: float      # -1.0 (strong sell) .. +1.0 (strong buy)
    reason: str


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    # loss.replace(0, NA) turns a zero-average-loss window (every day in the
    # lookback period was a gain -- an uninterrupted rally) into NaN via
    # division, when the mathematically correct RSI there is 100, the
    # maximum/most-overbought reading, not "unknown". Patch that specific
    # case back to 100. A fully flat window (loss==0 AND gain==0, i.e. the
    # price never moved) has no real signal and is correctly left as NaN,
    # same as a too-short window at the start of the series.
    rsi = rsi.where(~((loss == 0) & (gain > 0)), 100.0)
    return rsi


def compute_indicators(close: pd.Series) -> pd.DataFrame:
    """SMA20/50/200 and RSI for every day of a Close series, computed once.
    All are causal (day i only uses data up to day i), so reading row i is
    identical to computing on close.iloc[:i+1]."""
    return pd.DataFrame({
        "price": close,
        "sma20": close.rolling(20).mean(),
        "sma50": close.rolling(50).mean(),
        "sma200": close.rolling(200).mean(),
        "rsi": _rsi(close).astype(float),
    })


def score_from_indicators(
    price: float, sma20: float, sma50: float, sma200: float, rsi: float
) -> tuple[str, float, str]:
    """The single source of truth for the scoring rules, applied to one day's
    indicator values. Used by score_from_close() (live) and backtester.py."""
    above_200 = price > sma200

    if price > sma20 > sma50:
        trend_score = 0.6
    elif price > sma50:
        trend_score = 0.3
    elif above_200:
        # short-term dip below the 50-day, but the long-term (200-day) trend
        # is still up -- hold through this, don't sell.
        trend_score = -0.05
    else:
        # below both the 50-day AND 200-day -- treat as a real trend break.
        trend_score = -0.5

    overbought_penalty = 0.0
    if pd.notna(rsi) and rsi > 75:
        overbought_penalty = -0.5
    elif pd.notna(rsi) and rsi < 30:
        overbought_penalty = 0.2

    score = max(-1.0, min(1.0, trend_score + overbought_penalty))

    if score >= 0.4:
        action = "BUY"
    elif score <= -0.3:
        action = "SELL"
    else:
        action = "HOLD"

    reason = f"price vs SMA50/200, RSI={rsi:.0f}" if pd.notna(rsi) else "trend-only"
    return action, round(score, 2), reason


def score_from_close(close: pd.Series) -> tuple[str, float, str]:
    """Scores the last day of a Close price series (live use)."""
    if len(close) < 210:
        return "HOLD", 0.0, "insufficient data for 200d trend filter"
    last = compute_indicators(close).iloc[-1]
    return score_from_indicators(
        last["price"], last["sma20"], last["sma50"], last["sma200"], last["rsi"]
    )


def score_symbol(symbol: str) -> Signal:
    bars = get_historical_bars(symbol, period="2y")
    if bars.empty:
        return Signal(symbol, "HOLD", 0.0, "insufficient data")
    action, score, reason = score_from_close(bars["Close"])
    return Signal(symbol, action, score, reason)


def score_watchlist(symbols: list[str]) -> list[Signal]:
    signals = [score_symbol(s) for s in symbols]
    for s in signals:
        log.info("Signal %s: %s (score=%.2f, %s)", s.symbol, s.action, s.score, s.reason)
    return signals
