"""
The guardrails. Every proposed order passes through here before it is ever
sent to Alpaca -- this is the piece that would have stopped COF from reaching
32% of the portfolio and UNH from reaching 21%.

Nothing in strategy.py is trusted to know about portfolio-level risk; it only
scores individual symbols. This module is the only place that is allowed to
say "no" based on portfolio-wide exposure.
"""
from __future__ import annotations
import json
import os
from dataclasses import dataclass
from datetime import datetime
import pytz

from .config import RISK, WATCHLIST
from .logging_setup import get_logger

log = get_logger(__name__)

_DAY_STATE_FILE = os.path.join("data", "day_state.json")
_NY_TZ = pytz.timezone("America/New_York")


@dataclass
class Position:
    symbol: str
    market_value: float


@dataclass
class PortfolioState:
    equity: float
    cash: float
    positions: list[Position]

    def position_value(self, symbol: str) -> float:
        for p in self.positions:
            if p.symbol == symbol:
                return p.market_value
        return 0.0

    def sector_value(self, sector: str) -> float:
        return sum(
            p.market_value for p in self.positions
            if WATCHLIST.get(p.symbol) == sector
        )


@dataclass
class OrderDecision:
    symbol: str
    approved: bool
    reason: str
    max_dollar_amount: float = 0.0


def check_buy(symbol: str, proposed_dollar_amount: float, portfolio: PortfolioState) -> OrderDecision:
    """Returns whether a proposed BUY is allowed, and if so, caps the dollar
    amount so the position/sector limits are respected even if the strategy
    asked for more."""
    if portfolio.equity <= 0:
        return OrderDecision(symbol, False, "no equity data")

    sector = WATCHLIST.get(symbol, "Unknown")

    current_position_value = portfolio.position_value(symbol)
    position_cap_dollars = RISK.max_position_pct * portfolio.equity
    room_in_position = position_cap_dollars - current_position_value

    current_sector_value = portfolio.sector_value(sector)
    sector_cap_dollars = RISK.max_sector_pct * portfolio.equity
    room_in_sector = sector_cap_dollars - current_sector_value

    min_cash_dollars = RISK.min_cash_pct * portfolio.equity
    room_in_cash = portfolio.cash - min_cash_dollars

    allowed_amount = min(proposed_dollar_amount, room_in_position, room_in_sector, room_in_cash)

    if allowed_amount <= 0:
        reasons = []
        if room_in_position <= 0:
            reasons.append(f"{symbol} already at/above {RISK.max_position_pct:.0%} position cap")
        if room_in_sector <= 0:
            reasons.append(f"{sector} sector already at/above {RISK.max_sector_pct:.0%} cap")
        if room_in_cash <= 0:
            reasons.append(f"would breach {RISK.min_cash_pct:.0%} minimum cash reserve")
        reason = "; ".join(reasons) or "no room for this trade"
        log.warning("BLOCKED buy %s: %s", symbol, reason)
        return OrderDecision(symbol, False, reason)

    if allowed_amount < proposed_dollar_amount:
        log.info(
            "TRIMMED buy %s from $%.2f to $%.2f to respect risk caps",
            symbol, proposed_dollar_amount, allowed_amount,
        )

    return OrderDecision(symbol, True, "within risk limits", round(allowed_amount, 2))


def _load_day_state(seed_equity: float | None = None) -> dict:
    """Loads today's persisted per-day state (start-of-day equity, symbols
    already bought today), resetting it if the NY trading date has rolled
    over since the last read. Shared by get_or_set_day_start_equity(),
    already_bought_today(), and mark_bought_today() so they always agree on
    what "today" means and never step on each other's data."""
    today = datetime.now(_NY_TZ).strftime("%Y-%m-%d")

    state = {}
    if os.path.exists(_DAY_STATE_FILE):
        try:
            with open(_DAY_STATE_FILE) as f:
                state = json.load(f)
        except (json.JSONDecodeError, OSError):
            state = {}

    if state.get("date") != today:
        # Not persisted here: reads must be side-effect free so --dry-run never
        # touches day_state.json. The reset is written on the next real save.
        state = {"date": today, "start_equity": seed_equity, "symbols_bought_today": []}

    return state


def _save_day_state(state: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_DAY_STATE_FILE), exist_ok=True)
        with open(_DAY_STATE_FILE, "w") as f:
            json.dump(state, f)
    except OSError as exc:
        log.error("Could not persist day state: %s", exc)


def get_or_set_day_start_equity(current_equity: float, persist: bool = True) -> float:
    """Persists the first equity reading of each NY trading day and returns
    it. Fixes a real bug from v1: the daily loss halt was comparing two
    equity readings taken moments apart within the same cycle (which could
    never meaningfully differ), instead of the actual start of the trading
    day -- so the circuit breaker could never realistically trip. This
    survives process restarts too, since it's read from disk, not memory."""
    state = _load_day_state(seed_equity=current_equity)
    if state.get("start_equity") is None:
        state["start_equity"] = current_equity
    if persist:
        _save_day_state(state)
    return state.get("start_equity", current_equity)


def already_bought_today(symbol: str) -> bool:
    """True if a BUY for this symbol has already been submitted today (NY
    trading date). Guards against an accidental double-run of `trader.main`
    (e.g. run twice by hand, or a manual run plus the scheduler) silently
    stacking up multiple buys of the same symbol in one day."""
    state = _load_day_state()
    return symbol in state.get("symbols_bought_today", [])


def mark_bought_today(symbol: str) -> None:
    """Records that a BUY for this symbol was submitted today, so a later
    run/cycle today skips it. Resets automatically at the next NY trading
    day via _load_day_state()."""
    state = _load_day_state()
    bought = set(state.get("symbols_bought_today", []))
    bought.add(symbol)
    state["symbols_bought_today"] = sorted(bought)
    _save_day_state(state)


def check_daily_loss_halt(starting_equity: float, current_equity: float) -> bool:
    """Returns True if new BUYS should be halted for the rest of the day."""
    if starting_equity <= 0:
        return False
    change_pct = (current_equity - starting_equity) / starting_equity
    if change_pct <= RISK.daily_loss_halt_pct:
        log.error(
            "DAILY LOSS HALT triggered: equity down %.1f%% today (limit %.1f%%). No new buys this cycle.",
            change_pct * 100, RISK.daily_loss_halt_pct * 100,
        )
        return True
    return False
