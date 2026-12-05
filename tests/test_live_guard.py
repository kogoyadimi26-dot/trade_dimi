import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHRASE = "I_UNDERSTAND_THIS_USES_REAL_MONEY"


def load_config(**env):
    """Import trader.config in a clean subprocess with the given environment."""
    full = {k: v for k, v in os.environ.items() if not k.startswith(("ALPACA_", "CONFIRM_"))}
    full.update(ALPACA_API_KEY="k", ALPACA_SECRET_KEY="s", **env)
    return subprocess.run(
        [sys.executable, "-c", "import trader.config as c; print(c.LIVE_TRADING)"],
        cwd=ROOT, env=full, capture_output=True, text=True,
    )


def test_paper_is_default_and_allowed():
    r = load_config(ALPACA_PAPER="true")
    assert r.returncode == 0 and r.stdout.strip() == "False"


def test_live_refused_without_confirmation():
    r = load_config(ALPACA_PAPER="false")
    assert r.returncode != 0 and "REAL-MONEY" in r.stderr


def test_live_refused_with_wrong_confirmation():
    r = load_config(ALPACA_PAPER="false", CONFIRM_LIVE_TRADING="yes")
    assert r.returncode != 0


def test_live_allowed_only_with_exact_confirmation():
    r = load_config(ALPACA_PAPER="false", CONFIRM_LIVE_TRADING=PHRASE)
    assert r.returncode == 0 and r.stdout.strip() == "True"
