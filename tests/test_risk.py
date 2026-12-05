from trader.risk_manager import PortfolioState, Position, check_buy, check_daily_loss_halt


def portfolio(equity=100_000.0, cash=None, positions=None):
    return PortfolioState(
        equity=equity,
        cash=equity if cash is None else cash,
        positions=[Position(s, v) for s, v in (positions or {}).items()],
        last_equity=equity,
    )


def test_position_cap():
    """Buy is trimmed so the position stays <= 12% of equity."""
    p = portfolio(positions={"COF": 11_000.0})
    decision = check_buy("COF", 5_000.0, p)
    assert decision.approved
    assert 11_000.0 + decision.max_dollar_amount <= 0.12 * p.equity + 0.01
    assert decision.max_dollar_amount == 1_000.0

    assert not check_buy("COF", 5_000.0, portfolio(positions={"COF": 12_000.0})).approved


def test_cash_reserve():
    """Buy is blocked if it would leave < 5% cash."""
    # 6k cash, 5k reserve -> only 1k may be spent
    decision = check_buy("NVDA", 5_000.0, portfolio(cash=6_000.0))
    assert decision.approved and decision.max_dollar_amount == 1_000.0
    # already at the reserve -> blocked
    assert not check_buy("NVDA", 100.0, portfolio(cash=5_000.0)).approved


def test_loss_halt():
    assert check_daily_loss_halt(100_000, 94_000) is True
    assert check_daily_loss_halt(100_000, 96_000) is False
