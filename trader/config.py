"""
Central configuration. Loads secrets from environment (.env) and defines the
risk rules that govern every trade the system is allowed to make.

Tune WATCHLIST and the RISK_* constants for your own situation, but think hard
before loosening the risk limits -- they exist specifically because a 32%
single-position weight (COF) and 21% (UNH) is what happened without them.
"""
import math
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

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "").strip().strip("\"'")
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "").strip().strip("\"'")
ALPACA_PAPER = os.getenv("ALPACA_PAPER", "true").lower() == "true"


def _is_missing(value: str) -> bool:
    """Empty, or still the placeholder text from .env.example (your_paper_...)."""
    v = value.strip().lower()
    return not v or v.startswith("your_") or v.startswith("<")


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


# Tradable watchlist. Sector is used only for the sector-cap risk check, which
# matches on the label -- so every name in a sector MUST use the same label
# (all banks are "Financials"), or the 30% cap is meaningless.
# Every symbol here was verified tradable + fractionable on Alpaca (the bot
# places dollar-amount orders) and has 2y of IEX daily bars.
WATCHLIST = {
    # Technology
    "NVDA": "Technology",
    "TSM": "Technology",
    "QQQ": "Technology",  # broad ETF, tagged by its dominant weighting
    # Broad market
    "SPY": "Broad Market",
    # Financials (one label so the sector cap counts COF + BAC together)
    "COF": "Financials",
    "BAC": "Financials",
    # Healthcare / Communication
    "UNH": "Healthcare",
    "NFLX": "Communication Services",
    # Materials / mining -- 1y backtest: strategy beat buy & hold (Dec 2026)
    "FCX": "Materials",
    # Real estate (REITs) -- both beat buy & hold in the same backtest
    "O": "Real Estate",
    "PLD": "Real Estate",
}

# Watch-only universe: scored and logged every cycle for visibility, but NEVER
# passed to execute_signals() -- no orders are ever placed for these.
# Labels use standard GICS sector names so a name can be promoted to WATCHLIST
# later without breaking the sector cap.
# NEM / KO / PEP lost to buy & hold in the Dec 2026 backtest, so they are tracked
# here instead of traded. Re-run `python -m trader.backtester` before promoting.
# PBCRY (BCA ADR) is deliberately absent: IEX returns no daily bars for it.
WATCH_ONLY = {
    "NEM": "Materials",
    "KO": "Consumer Staples",
    "PEP": "Consumer Staples",
    "ADM": "Consumer Staples",
    "XOM": "Energy",
    "EQIX": "Real Estate",
    "UNP": "Industrials",
}

# Live sizing: each symbol is a "sleeve" that is either fully in (at this
# fraction of equity) or fully out, matching the backtest.
# It scales DOWN with the watchlist so that if every symbol signalled BUY at
# once the targets still fit inside equity minus the cash reserve -- otherwise
# the symbols earlier in the list would take all the cash and later ones would
# never get funded. Capped at 10%; adding companies automatically shrinks it.
_MAX_TARGET_PCT = 0.10
TARGET_POSITION_PCT = min(
    _MAX_TARGET_PCT,
    math.floor((1 - RISK.min_cash_pct) / len(WATCHLIST) * 100) / 100,
)
# Don't bother topping up a position that is within this fraction of equity
# of its target (avoids tiny orders as prices drift).
REBALANCE_BAND_PCT = 0.01

if TARGET_POSITION_PCT >= RISK.max_position_pct:
    raise RuntimeError(
        f"TARGET_POSITION_PCT ({TARGET_POSITION_PCT:.0%}) must be below "
        f"max_position_pct ({RISK.max_position_pct:.0%})."
    )
