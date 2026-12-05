"""
Talks to Alpaca's Trading API. Everything here operates against whichever
account the ALPACA_API_KEY/SECRET belong to -- config.py already refuses to
run unless ALPACA_PAPER=true, so this is paper-only by construction until you
deliberately remove that guard.
"""
from __future__ import annotations
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

from .config import (
    ALPACA_API_KEY,
    ALPACA_SECRET_KEY,
    ALPACA_PAPER,
    REBALANCE_BAND_PCT,
    RISK,
    TARGET_POSITION_PCT,
)
from .risk_manager import (
    PortfolioState,
    Position,
    check_buy,
    check_daily_loss_halt,
    already_bought_today,
    mark_bought_today,
)
from .logging_setup import get_logger

log = get_logger(__name__)

_client: TradingClient | None = None


def client() -> TradingClient:
    global _client
    if _client is None:
        _client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=ALPACA_PAPER)
    return _client


def market_is_open() -> bool:
    """Alpaca's own clock -- knows about holidays and early closes."""
    try:
        return bool(client().get_clock().is_open)
    except Exception as exc:
        log.error("Could not read Alpaca market clock: %s -- treating market as CLOSED", exc)
        return False


def get_portfolio_state() -> PortfolioState:
    account = client().get_account()
    positions = client().get_all_positions()
    return PortfolioState(
        equity=float(account.equity),
        cash=float(account.cash),
        positions=[Position(p.symbol, float(p.market_value)) for p in positions],
        last_equity=float(account.last_equity),
    )


def submit_buy(symbol: str, dollar_amount: float):
    if dollar_amount < 1:
        log.info("Skipping %s: amount too small ($%.2f)", symbol, dollar_amount)
        return None
    order = MarketOrderRequest(
        symbol=symbol,
        notional=round(dollar_amount, 2),
        side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY,
    )
    result = client().submit_order(order)
    log.info("Submitted BUY %s $%.2f -> order id %s", symbol, dollar_amount, result.id)
    return result


def submit_sell_all(symbol: str):
    try:
        result = client().close_position(symbol)
        log.info("Submitted SELL (close) %s -> order id %s", symbol, getattr(result, "id", "?"))
        return result
    except Exception as exc:
        log.warning("Could not close position %s (maybe none held): %s", symbol, exc)
        return None


def execute_signals(signals, dry_run: bool = False, target_position_pct: float = TARGET_POSITION_PCT):
    """Runs proposed signals through the risk manager, then places whatever
    survives. Returns a list of (symbol, action_taken) for logging/review.

    Fixed vs. v1:
    - The daily-loss-halt check compares against Alpaca's last_equity (the
      previous close), so overnight gaps count toward the -5% limit.
    - The in-memory portfolio snapshot is updated after each order placed
      THIS cycle, so a second BUY (or a BUY right after a SELL) in the same
      run sees the effect of the earlier order instead of checking against a
      stale snapshot -- otherwise two buys in the same sector could each
      look fine individually and jointly breach the sector cap.
    - BUY sizing targets target_position_pct of equity per symbol: buy the
      gap up to target (if it exceeds REBALANCE_BAND_PCT of equity); the risk
      manager still trims it to the position/sector/cash caps. SELL closes
      the whole position.
    - dry_run=True runs every check but never submits orders or writes
      day_state.json.
    - One symbol failing to execute (e.g. a transient Alpaca API error) no
      longer aborts the rest of that cycle's signals.
    """
    portfolio = get_portfolio_state()
    results = []
    tag = "[dry-run] would " if dry_run else ""

    halted = check_daily_loss_halt(portfolio.last_equity, portfolio.equity)

    orders_this_cycle = 0

    for sig in signals:
        try:
            if sig.action == "SELL":
                if portfolio.position_value(sig.symbol) <= 0:
                    results.append((sig.symbol, "SELL signal (no position held)"))
                    continue
                if dry_run:
                    log.info("[dry-run] would SELL (close) %s", sig.symbol)
                else:
                    submit_sell_all(sig.symbol)
                for p in portfolio.positions:
                    if p.symbol == sig.symbol:
                        p.market_value = 0.0
                results.append((sig.symbol, f"{tag}SELL"))

            elif sig.action == "BUY":
                if already_bought_today(sig.symbol):
                    log.info("Skipping BUY %s: already bought today", sig.symbol)
                    results.append((sig.symbol, "SKIPPED (already bought today)"))
                    continue
                if halted:
                    log.info("Skipping BUY %s: daily loss halt active", sig.symbol)
                    results.append((sig.symbol, "SKIPPED (loss halt)"))
                    continue
                if orders_this_cycle >= RISK.max_orders_per_cycle:
                    log.info("Skipping BUY %s: max orders per cycle reached", sig.symbol)
                    results.append((sig.symbol, "SKIPPED (order cap)"))
                    continue

                gap = target_position_pct * portfolio.equity - portfolio.position_value(sig.symbol)
                if gap < REBALANCE_BAND_PCT * portfolio.equity:
                    log.info("Skipping BUY %s: position already within %.0f%% of target",
                             sig.symbol, REBALANCE_BAND_PCT * 100)
                    results.append((sig.symbol, "SKIPPED (at target)"))
                    continue

                decision = check_buy(sig.symbol, gap, portfolio)
                if decision.approved:
                    if dry_run:
                        log.info("[dry-run] would BUY %s $%.2f", sig.symbol, decision.max_dollar_amount)
                    else:
                        submit_buy(sig.symbol, decision.max_dollar_amount)
                        mark_bought_today(sig.symbol)
                    orders_this_cycle += 1
                    results.append((sig.symbol, f"{tag}BUY ${decision.max_dollar_amount:.2f}"))

                    portfolio.cash -= decision.max_dollar_amount
                    existing = next((p for p in portfolio.positions if p.symbol == sig.symbol), None)
                    if existing:
                        existing.market_value += decision.max_dollar_amount
                    else:
                        portfolio.positions.append(Position(sig.symbol, decision.max_dollar_amount))
                else:
                    results.append((sig.symbol, f"BLOCKED ({decision.reason})"))
            else:
                results.append((sig.symbol, "HOLD"))

        except Exception as exc:
            log.error("Unexpected error handling %s (%s): %s", sig.symbol, sig.action, exc)
            results.append((sig.symbol, f"ERROR ({exc})"))

    return results
