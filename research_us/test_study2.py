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


def _ref_walk_forward(curves, first_year, min_years, score):
    """原本逐年呼叫 metrics 的參考實作（只回傳每年選中）。"""
    from research_index.engine import metrics
    years = sorted({d[:4] for d in next(iter(curves.values()))["date"]})
    out = []
    for y in years:
        if int(y) < first_year:
            continue
        best, best_k = -np.inf, None
        for k, c in curves.items():
            past = c[c["date"].str[:4] < y]
            if past["date"].str[:4].nunique() < min_years:
                continue
            m = metrics(past)
            s = m["cagr"] if score == "cagr" else m["cagr"] / max(abs(m["max_dd"]), 1.0)
            if np.isfinite(s) and s > best:
                best, best_k = s, k
        if best_k is not None:
            out.append((y, best_k))
    return out


def test_walk_forward_fast_matches_metrics():
    rng = np.random.default_rng(5)
    d = pd.bdate_range("2000-01-03", "2011-12-30").strftime("%Y-%m-%d")
    curves = {f"c{i}": pd.DataFrame({"date": d, "equity": np.cumprod(1 + rng.normal(0.0003, 0.01 + i * 0.001, len(d)))})
              for i in range(30)}
    for s in ("cagr", "calmar"):
        t, ch = walk_forward(curves, 2003, 3, s)
        assert list(zip(t["年"], t["選中"])) == _ref_walk_forward(curves, 2003, 3, s)
        assert len(ch) == (d.str[:4] >= "2003").sum()


def test_walk_forward_all_skipped_returns_empty():
    a = _curve(lambda d: 0.01, years=range(2000, 2003))
    t, ch = walk_forward({"A": a}, first_year=2000, min_years=5)
    assert t.empty and ch.empty


def test_walk_forward_carries_w3x():
    a = _curve(lambda d: 0.01).assign(w_3x=0.5)
    _, ch = walk_forward({"A": a}, first_year=2006, min_years=5)
    assert "w_3x" in ch and (ch["w_3x"] == 0.5).all()
