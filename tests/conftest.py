import os
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

# Must be set before anything imports trader.config (it validates the keys).
os.environ["ALPACA_API_KEY"] = "test-key"
os.environ["ALPACA_SECRET_KEY"] = "test-secret"
os.environ["ALPACA_PAPER"] = "true"

import pytest

from trader import executor, risk_manager


@pytest.fixture(autouse=True)
def isolated_day_state(tmp_path, monkeypatch):
    """Never touch the real data/day_state.json."""
    path = tmp_path / "data" / "day_state.json"
    monkeypatch.setattr(risk_manager, "_DAY_STATE_FILE", path)
    monkeypatch.setattr(risk_manager, "DATA_DIR", path.parent)
    return path


@pytest.fixture
def make_client(monkeypatch):
    """Returns a factory that installs a mocked Alpaca TradingClient."""

    def _make(equity=100_000.0, cash=None, last_equity=None, positions=None, market_open=True):
        client = MagicMock()
        client.get_account.return_value = NS(
            equity=str(equity),
            cash=str(equity if cash is None else cash),
            last_equity=str(equity if last_equity is None else last_equity),
        )
        client.get_all_positions.return_value = [
            NS(symbol=s, market_value=str(v)) for s, v in (positions or {}).items()
        ]
        client.get_clock.return_value = NS(is_open=market_open)
        monkeypatch.setattr(executor, "_client", client)
        return client

    return _make


def sig(symbol, action):
    return NS(symbol=symbol, action=action)
