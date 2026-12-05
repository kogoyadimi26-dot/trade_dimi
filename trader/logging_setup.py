"""Structured logging: every decision the system makes is written to a file,
not just printed, so you have a record to review even if you weren't watching.

The root logger is configured exactly once (file + console); get_logger() just
hands back a named logger that propagates to it, so no duplicate lines."""
import logging
from logging.handlers import TimedRotatingFileHandler

from .config import LOG_DIR

_configured = False


def _configure_root() -> None:
    global _configured
    if _configured:
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    fh = TimedRotatingFileHandler(
        LOG_DIR / "trader.log", when="midnight", backupCount=90, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(fh)
    root.addHandler(ch)
    _configured = True


def get_logger(name: str) -> logging.Logger:
    _configure_root()
    return logging.getLogger(name)
