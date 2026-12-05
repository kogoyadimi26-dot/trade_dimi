"""
Market data access.

- get_historical_bars(): daily OHLCV history, used by the backtester and by
  the strategy for momentum/trend calculations. Uses yfinance since it's free
  and fine for research use.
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
import pandas as pd
import yfinance as yf

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestQuoteRequest
from .config import ALPACA_API_KEY, ALPACA_SECRET_KEY
from .logging_setup import get_logger

log = get_logger(__name__)

_data_client: StockHistoricalDataClient | None = None


def _client() -> StockHistoricalDataClient:
    global _data_client
    if _data_client is None:
        _data_client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
    return _data_client


def get_historical_bars(symbol: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """Daily OHLCV history for backtesting/signal calculations. Returns empty
    DataFrame (never raises) if the fetch fails, so a bad symbol doesn't crash
    a whole cycle -- callers should treat empty as 'skip this symbol'."""
    try:
        df = yf.Ticker(symbol).history(period=period, interval=interval)
        # Yahoo sometimes includes a stub row for the still-in-progress
        # trading day (volume present, OHLC not yet populated) -- drop any
        # row with no Close so a live/incomplete bar can't poison rolling
        # averages, RSI, or a backtest's final-day valuation.
        if not df.empty:
            df = df.dropna(subset=["Close"])
        if df.empty:
            log.warning("No historical data returned for %s", symbol)
        return df
    except Exception as exc:  # network hiccups happen; never let one symbol kill the run
        log.error("Failed to fetch history for %s: %s", symbol, exc)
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
