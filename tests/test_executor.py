import json
from datetime import datetime, timedelta

import pytz

from tests.conftest import sig
from trader import config, executor, main, risk_manager


def notional_total(client, symbols=None):
    calls = client.submit_order.call_args_list
    return sum(
        c.args[0].notional for c in calls
        if symbols is None or c.args[0].symbol in symbols
    )


def test_loss_halt_blocks_buys(make_client):
    """last_equity 100k / equity 94k -> buys halted; 96k -> allowed."""
    client = make_client(equity=94_000, last_equity=100_000)
    r = executor.execute_signals([sig("NVDA", "BUY")])
    assert r == [("NVDA", "SKIPPED (loss halt)")]
    client.submit_order.assert_not_called()

    client = make_client(equity=96_000, last_equity=100_000)
    executor.execute_signals([sig("NVDA", "BUY")])
    assert client.submit_order.call_count == 1


def test_sector_stacking(make_client):
    """NVDA + TSM + QQQ in one cycle never push Technology above 30%."""
    client = make_client(equity=100_000)
    # A 12% target on three tech names would be 36% without the sector cap.
    executor.execute_signals(
        [sig("NVDA", "BUY"), sig("TSM", "BUY"), sig("QQQ", "BUY")],
        target_position_pct=0.12,
    )
    total = notional_total(client)
    assert total <= 30_000 + 0.01
    assert total == 30_000  # filled right up to the cap, third order trimmed


def test_sell_not_held(make_client):
    """SELL for a stock not held -> no close_position call."""
    client = make_client(positions={"NVDA": 5_000})
    r = executor.execute_signals([sig("COF", "SELL"), sig("NVDA", "SELL")])
    assert r[0] == ("COF", "SELL signal (no position held)")
    assert [c.args[0] for c in client.close_position.call_args_list] == ["NVDA"]


def test_market_closed(make_client, monkeypatch):
    """Mocked clock is_open=False -> no submit calls."""
    client = make_client(market_open=False)
    monkeypatch.setattr(main, "score_watchlist", lambda syms: [sig(s, "BUY") for s in syms])
    assert main.run_cycle() == []
    client.submit_order.assert_not_called()
    client.close_position.assert_not_called()


def test_market_clock_error_counts_as_closed(make_client):
    client = make_client()
    client.get_clock.side_effect = RuntimeError("down")
    assert executor.market_is_open() is False


def test_dry_run(make_client, monkeypatch, isolated_day_state):
    """Dry run -> no submit calls, day_state.json untouched."""
    client = make_client(market_open=False, positions={"SPY": 5_000})
    monkeypatch.setattr(
        main, "score_watchlist",
        lambda syms: [sig("NVDA", "BUY"), sig("SPY", "SELL")] if "NVDA" in syms else [],
    )
    results = main.run_cycle(dry_run=True)
    expected = f"[dry-run] would BUY ${config.TARGET_POSITION_PCT * 100_000:.2f}"
    assert [o for _, o in results] == [expected, "[dry-run] would SELL"]
    client.submit_order.assert_not_called()
    client.close_position.assert_not_called()
    assert not isolated_day_state.exists()


def test_bought_today_rollover(isolated_day_state):
    """State from yesterday's NY date is reset."""
    ny = pytz.timezone("America/New_York")
    yesterday = (datetime.now(ny) - timedelta(days=1)).strftime("%Y-%m-%d")
    isolated_day_state.parent.mkdir(parents=True)
    isolated_day_state.write_text(json.dumps({"date": yesterday, "symbols_bought_today": ["NVDA"]}))

    assert risk_manager.already_bought_today("NVDA") is False

    risk_manager.mark_bought_today("TSM")
    state = json.loads(isolated_day_state.read_text())
    assert state["date"] == datetime.now(ny).strftime("%Y-%m-%d")
    assert state["symbols_bought_today"] == ["TSM"]
