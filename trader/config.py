"""
Central configuration. Loads secrets from environment (.env) and defines the
risk rules that govern every trade the system is allowed to make.

Tune WATCHLIST and the RISK_* constants for your own situation, but think hard
before loosening the risk limits -- they exist specifically because a 32%
single-position weight (COF) and 21% (UNH) is what happened without them.
"""
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Absolute paths anchored to the project root, so logs/data land in the same
# place no matter where the program is launched from (e.g. systemd's cwd).
BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR / ".env")

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "")
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"


def _is_missing(value: str) -> bool:
    """Empty, or still the placeholder text from .env.example (your_paper_...)."""
    return not value.strip() or value.strip().lower().startswith("your_")


if _is_missing(ALPACA_API_KEY) or _is_missing(ALPACA_SECRET_KEY):
    raise RuntimeError(
        "ALPACA_API_KEY / ALPACA_SECRET_KEY are missing or still placeholders. "
        f"Put your Alpaca keys (paper unless going live) in {BASE_DIR / '.env'} (see .env.example)."
    )

# Going live is a deliberate, two-part opt-in so it can never happen by accident:
#   ALPACA_PAPER=false  AND  CONFIRM_LIVE_TRADING=<the exact phrase below>.
# Read deploy/LIVE.md and finish its checklist before setting either.
LIVE_CONFIRMATION = "I_UNDERSTAND_THIS_USES_REAL_MONEY"
LIVE_TRADING = not ALPACA_PAPER

if LIVE_TRADING and os.getenv("CONFIRM_LIVE_TRADING", "") != LIVE_CONFIRMATION:
    raise RuntimeError(
        "ALPACA_PAPER=false would trade a REAL-MONEY account. Refusing to start "
        "without CONFIRM_LIVE_TRADING=" + LIVE_CONFIRMATION + ". "
        "Finish the checklist in deploy/LIVE.md first, or set ALPACA_PAPER=true."
    )


@dataclass(frozen=True)
class RiskLimits:
    # Max % of total portfolio equity any single position may reach.
    max_position_pct: float = 0.12
    # Max % of total portfolio equity any single sector may reach.
    max_sector_pct: float = 0.30
    # Minimum cash the system must always leave sitting uninvested.
    min_cash_pct: float = 0.05
    # Max number of new orders the system will place in a single run,
    # regardless of how many opportunities the strategy finds.
    max_orders_per_cycle: int = 3
    # Hard daily loss circuit breaker: if realized+unrealized P&L drops below
    # this fraction of starting equity in a day, the executor refuses new buys.
    daily_loss_halt_pct: float = -0.05


RISK = RiskLimits()

# Live sizing: each symbol is a "sleeve" that is either fully in (at this
# fraction of equity) or fully out, matching the backtest. Must stay below
# RISK.max_position_pct; the risk manager still caps every order.
TARGET_POSITION_PCT = 0.10
# Don't bother topping up a position that is within this fraction of equity
# of its target (avoids tiny orders as prices drift).
REBALANCE_BAND_PCT = 0.01

if TARGET_POSITION_PCT >= RISK.max_position_pct:
    raise RuntimeError(
        f"TARGET_POSITION_PCT ({TARGET_POSITION_PCT:.0%}) must be below "
        f"max_position_pct ({RISK.max_position_pct:.0%})."
    )

# Starter watchlist. Replace/expand with whatever universe you want the
# strategy to consider. Sector is used only for the sector-cap risk check --
# keep it accurate or the sector cap is meaningless.
WATCHLIST = {
    "NVDA": "Technology",
    "TSM": "Technology",
    "QQQ": "Technology",  # broad ETF, tagged by its dominant weighting
    "SPY": "Broad Market",
    "COF": "Financials",
    "UNH": "Healthcare",
    "NFLX": "Communication Services",
}

# Watch-only universe: scored and logged every cycle for visibility into
# other sectors, but NEVER passed to execute_signals() -- no orders are ever
# placed for these. Purely informational, added Sept 16 2026 so Dimi can
# track sectors beyond the 7 symbols actually being auto-traded.
WATCH_ONLY = {
    "KO": "F&B",
    "ADM": "Agriculture",
    "XOM": "Energy",
    "EQIX": "Data Centers",
    "UNP": "Logistics",
    "BAC": "Banks",
}
