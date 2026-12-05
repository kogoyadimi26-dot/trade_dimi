"""
Market data access.

- get_historical_bars(): daily OHLCV history, used by the backtester and by
  the strategy for momentum/trend calculations. Uses Alpaca's free IEX feed
  (split/dividend adjusted, completed daily bars only).
- get_latest_quote(): live/paper quote from Alpaca's own data API. NOT
  currently called anywhere -- submit_buy() in executor.py places a
  notional-dollar market order without checking a live quote first, so this
  function is just available for future use (e.g. estimating fill price
  before an order, or a sanity check against a stale/bad historical bar).
  Kept rather than deleted since it's a small, self-contained, working piece
  that a future change (limit orders, a pre-trade price sanity check) would
  likely want.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone

import pandas as pd

from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
from alpaca.data.timeframe import TimeFrame
from .config import ALPACA_API_KEY, ALPACA_SECRET_KEY
from .logging_setup import get_logger

log = get_logger(__name__)

_data_client: StockHistoricalDataClient | None = None


def _client() -> StockHistoricalDataClient:
    global _data_client
    if _data_client is None:
        _data_client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
    return _data_client


_PERIOD_DAYS = {"1y": 365, "2y": 730, "3y": 1095}


def get_historical_bars(symbol: str, period: str = "2y") -> pd.DataFrame:
    """Daily OHLCV history (columns Open/High/Low/Close/Volume, indexed by NY
    date) for backtesting/signal calculations. Returns an empty DataFrame
    (never raises) if the fetch fails, so a bad symbol doesn't crash a whole
    cycle -- callers should treat empty as 'skip this symbol'."""
    try:
        end = datetime.now(timezone.utc)
        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=TimeFrame.Day,
            start=end - timedelta(days=_PERIOD_DAYS.get(period, 730)),
            end=end,
            feed=DataFeed.IEX,
            adjustment=Adjustment.ALL,  # split/dividend adjusted (NVDA split!)
        )
        df = _client().get_stock_bars(req).df
        if df.empty:
            log.warning("No bars for %s", symbol)
            return pd.DataFrame()
        df = df.xs(symbol, level="symbol")
        df.index = df.index.tz_convert("America/New_York").normalize()
        df = df.rename(columns=str.title)[["Open", "High", "Low", "Close", "Volume"]]
        # Drop today's still-forming bar so signals don't change during the day
        today_ny = pd.Timestamp.now(tz="America/New_York").normalize()
        df = df[df.index < today_ny]
        return df.dropna(subset=["Close"])
    except Exception as exc:  # network hiccups happen; never let one symbol kill the run
        log.error("Failed to fetch bars for %s: %s", symbol, exc)
        return pd.DataFrame()


def get_latest_quote(symbol: str) -> float | None:
    """Latest tradeable quote (mid of bid/ask) from Alpaca's own data feed --
    the source of truth right before an order is placed."""
    try:
        req = StockLatestQuoteRequest(symbol_or_symbols=symbol)
        quote = _client().get_stock_latest_quote(req)[symbol]
        if quote.bid_price and quote.ask_price:
            return (quote.bid_price + quote.ask_price) / 2
        return quote.ask_price or quote.bid_price
    except Exception as exc:
        log.error("Failed to fetch live quote for %s: %s", symbol, exc)
        return None
