from trader import config


def test_targets_fit_inside_equity_minus_cash_reserve():
    """If every watchlist symbol signalled BUY at once, the targets must not exceed
    equity minus the cash reserve (so later symbols still get funded)."""
    total = config.TARGET_POSITION_PCT * len(config.WATCHLIST)
    assert total <= 1 - config.RISK.min_cash_pct + 1e-9


def test_target_below_position_cap_and_ten_percent():
    assert config.TARGET_POSITION_PCT < config.RISK.max_position_pct
    assert config.TARGET_POSITION_PCT <= 0.10
