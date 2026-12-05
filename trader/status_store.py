"""Tiny persisted record of the last bot cycle, so the dashboard can show what
the bot did even though the cycle itself ran in another thread/process.

Best-effort only: a failure to write status must never break a trading cycle."""
from __future__ import annotations
import json
import os
from datetime import datetime, timezone

from .config import DATA_DIR
from .logging_setup import get_logger

log = get_logger(__name__)

STATUS_FILE = DATA_DIR / "status.json"


def record_cycle(status: str, *, dry_run: bool = False, note: str = "",
                 results=None, signals=None, watch_signals=None) -> None:
    payload = {
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,  # ok | market_closed | error
        "dry_run": dry_run,
        "note": note,
        "results": [{"symbol": s, "outcome": o} for s, o in (results or [])],
        "signals": [_sig(s) for s in (signals or [])],
        "watch_signals": [_sig(s) for s in (watch_signals or [])],
    }
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATUS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload))
        os.replace(tmp, STATUS_FILE)
    except OSError as exc:
        log.warning("Could not write status file: %s", exc)


def load_status() -> dict | None:
    try:
        return json.loads(STATUS_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _sig(s) -> dict:
    return {"symbol": s.symbol, "action": s.action,
            "score": getattr(s, "score", None), "reason": getattr(s, "reason", "")}
