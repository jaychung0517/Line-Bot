import numpy as np
import pandas as pd
import pytest

from research_ema.stocks import VERSIONS, clean_panel, run_stock, stock_bars

FLAGS = ["F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC", "F_OFF_TICK", "F_LIMIT", "F_GAP", "F_EMERGING"]


def panel(close, volume, factor=None, flags=None):
    n = len(close)
    c = np.asarray(close, float)
    df = pd.DataFrame({"code": "1234", "date": [f"2020-01-{i + 1:02d}" for i in range(n)], "open": c, "high": c * 1.01,
                       "low": c * 0.99, "close": c, "volume": volume, "money": 0,
                       "factor": np.ones(n) if factor is None else factor})
    for f in FLAGS:
        df[f] = False
    for i, f in (flags or []):
        df.loc[i, f] = True
    return df


def test_clean_panel_drops_flags_and_liquidity():
    vol = [2_000_000] * 8
    vol[3] = 0
    fac = np.ones(8)
    fac[5] = 0.5
    out = clean_panel(panel([10, 10, 10, 10, 10, 5, 5, 5], vol, fac, [(3, "F_NO_TRADE")]))
    assert out["date"].tolist() == [f"2020-01-0{i}" for i in (1, 2, 3, 5, 6, 7, 8)]
    assert out["adj_close"].tolist() == pytest.approx([5, 5, 5, 5, 5, 5, 5])
    # 5-bar average volume including today and the zero-volume day: bar 5 (index 4) = (2,2,2,0,2)/5 = 1.6M ≥ 1M
    assert out["liq"].tolist() == [False, False, False, True, True, True, True]
    assert out["tick_adj"].iloc[0] == pytest.approx(0.05 * 0.5)


def test_run_stock_versions_and_bh_rows():
    t = np.arange(420)
    close = np.round(100 * 1.002 ** t * (1 + 0.08 * np.sin(t / 15)), 1)
    g = clean_panel(panel(close, [3_000_000] * 420).assign(date=pd.bdate_range("2018-01-01", periods=420).strftime("%Y-%m-%d")))
    rows, trades = run_stock("1234", g)
    names = [r["version"] for r in rows]
    assert names == [v[0] for v in VERSIONS] + ["bh_main", "bh_cons"] and len(VERSIONS) == 8
    assert all(r["eligible"] for r in rows) and all(r["code"] == "1234" for r in rows)
    tr = pd.DataFrame(trades)
    assert (tr["version"] == "both_base_main").sum() > 0 and set(tr["code"]) == {"1234"}
    assert "y2018" in rows[0]


def test_run_stock_too_short_returns_empty():
    g = clean_panel(panel([10] * 60, [3_000_000] * 60))
    assert run_stock("1234", g) == ([], [])


def test_stock_bars_uses_adjusted_prices():
    g = clean_panel(panel([10] * 5, [3_000_000] * 5, factor=[1, 1, 0.5, 1, 1]))
    b = stock_bars(g)
    assert b.c.tolist() == pytest.approx([5, 5, 10, 10, 10]) and b.sc is b.c and not b.roll.any()


def test_eligible_requires_liquid_at_least_half_of_eval_bars():
    t = np.arange(420)
    close = np.round(100 * 1.002 ** t * (1 + 0.08 * np.sin(t / 15)), 1)
    dates = pd.bdate_range("2018-01-01", periods=420).strftime("%Y-%m-%d")
    rows, _ = run_stock("1234", clean_panel(panel(close, [500_000] * 420).assign(date=dates)))
    assert all(not r["eligible"] for r in rows) and rows[0]["liq_share"] == 0.0
    rows, _ = run_stock("1234", clean_panel(panel(close, [3_000_000] * 420).assign(date=dates)))
    assert rows[0]["liq_share"] == 1.0 and rows[0]["eligible"]
