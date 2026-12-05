"""
One full cycle: score the watchlist, run signals through risk management,
execute whatever survives against the (paper) Alpaca account.

Run this by hand first (`python -m trader.main`) and read the log output
before ever handing it to the scheduler.
"""
import argparse

from .config import LIVE_TRADING, WATCHLIST, WATCH_ONLY
from .strategy import score_watchlist
from .executor import execute_signals, get_portfolio_state, market_is_open
from .logging_setup import get_logger
from .status_store import record_cycle

log = get_logger(__name__)

def run_cycle(dry_run: bool = False):
    log.info("=== Starting cycle%s [%s account] ===", " (DRY RUN)" if dry_run else "",
             "LIVE REAL-MONEY" if LIVE_TRADING else "paper")
    try:
        portfolio = get_portfolio_state()
        log.info("Portfolio: equity=$%.2f cash=$%.2f positions=%d",
                  portfolio.equity, portfolio.cash, len(portfolio.positions))
    except Exception as exc:
        log.error(
            "Could not reach Alpaca account (%s). Check ALPACA_API_KEY/SECRET "
            "in .env are set to valid PAPER keys.", exc
        )
        record_cycle("error", dry_run=dry_run, note=f"Could not reach Alpaca account: {exc}")
        return []

    if not dry_run and not market_is_open():
        log.info("Market is closed (Alpaca clock) -- no orders this run. Use --dry-run to see signals.")
        record_cycle("market_closed", dry_run=dry_run, note="Market closed (Alpaca clock); no orders placed.")
        return []

    signals = score_watchlist(list(WATCHLIST.keys()))
    results = execute_signals(signals, dry_run=dry_run)

    log.info("=== Cycle complete ===")
    for symbol, outcome in results:
        log.info("  %s -> %s", symbol, outcome)

    watch_signals = []
    if WATCH_ONLY:
        log.info("--- Watch-only signals (tracking only, NOT auto-traded) ---")
        watch_signals = score_watchlist(list(WATCH_ONLY.keys()))
        for s in watch_signals:
            log.info("  [watch] %s -> %s (no order placed)", s.symbol, s.action)

    record_cycle("ok", dry_run=dry_run, results=results, signals=signals, watch_signals=watch_signals)

    return results


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run one trading cycle against Alpaca paper.")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Score signals and run risk checks, but place no orders and write no state.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    run_cycle(dry_run=_parse_args().dry_run)
