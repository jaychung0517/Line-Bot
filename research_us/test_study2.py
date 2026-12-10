import numpy as np
import pandas as pd

from research_us.study2 import neighbors, walk_forward


def _curve(daily, years=range(2000, 2010)):
    d = [f"{y}-{m:02d}-15" for y in years for m in range(1, 13)]
    r = np.array([daily(dt) for dt in d])
    return pd.DataFrame({"date": d, "equity": np.cumprod(1 + r)})


def test_walk_forward_picks_by_score():
    # A：年化高但 2001 年大跌；B：穩定小漲
    a = _curve(lambda d: -0.08 if d.startswith("2001") else 0.03)
    b = _curve(lambda d: 0.004)
    t, ch = walk_forward({"A": a, "B": b}, first_year=2006, min_years=5, score="cagr")
    assert set(t["選中"]) == {"A"} and list(ch.columns) == ["date", "equity"]
    t2, _ = walk_forward({"A": a, "B": b}, first_year=2006, min_years=5, score="calmar")
    assert set(t2["選中"]) == {"B"}
    # 串接曲線 2006 起，等於 A 的 2006 起報酬
    assert ch["date"].iloc[0].startswith("2006")
    ref = a[a["date"] >= "2006"]["equity"].to_numpy() / a[a["date"] < "2006"]["equity"].iloc[-1]
    assert np.allclose(ch["equity"].to_numpy(), ref)


def test_walk_forward_skips_year_without_history():
    a = _curve(lambda d: 0.01)
    t, _ = walk_forward({"A": a}, first_year=2002, min_years=5)
    assert t["年"].min() == "2005"


def test_neighbors_returns_adjacent_values():
    tab = pd.DataFrame({"ema_b": [40, 60, 100, 40, 60, 100], "band": [0.0, 0.0, 0.0, 0.02, 0.02, 0.02],
                        "年化%": [1, 5, 2, 3, 4, 3.5], "最大回落%": [-10] * 6})
    nb = neighbors(tab, {"ema_b": 60, "band": 0.0}, ["ema_b", "band"])
    got = {(r["參數"], r["值"]) for _, r in nb.iterrows()}
    assert got == {("ema_b", 40), ("ema_b", 100), ("band", 0.02)}
    assert set(nb.columns) >= {"參數", "值", "年化%", "最大回落%", "與選中差"}
