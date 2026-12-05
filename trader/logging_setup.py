"""Structured logging: every decision the system makes is written to a file,
not just printed, so you have a record to review even if you weren't watching."""
import logging
import os
from datetime import datetime
from .config import LOG_DIR


def get_logger(name: str) -> logging.Logger:
    os.makedirs(LOG_DIR, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger  # already configured

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    file_path = os.path.join(LOG_DIR, f"{datetime.now():%Y-%m-%d}.log")
    fh = logging.FileHandler(file_path)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger
