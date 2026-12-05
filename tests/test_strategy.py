import numpy as np
import pandas as pd

from trader.strategy import _rsi, score_from_close


def test_rsi_rally():
    """20 straight up days -> RSI = 100 -> overbought penalty -> not a BUY."""
    flat = [100.0 + (i % 3) for i in range(250)]
    rally = [flat[-1] + (i + 1) for i in range(20)]
    close = pd.Series(flat + rally)

    assert _rsi(close).iloc[-1] == 100.0
    action, score, _ = score_from_close(close)
    assert action != "BUY"
    assert score < 0.4
