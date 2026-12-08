import numpy as np
import pandas as pd

from research_v2.gg_swing import signals as S


def make_df(close, *, vol=5e6, factor_from=None, factor=1.0):
    """收盤路徑 → 日 K（開盤＝前收，高低各 ±0.5%）；a_* 為還原價（factor_from 之前乘 factor）。"""
    c = np.asarray(close, float)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * 1.005
    l = np.minimum(o, c) * 0.995
    v = np.full(len(c), float(vol)) if np.isscalar(vol) else np.asarray(vol, float)
    d = pd.DataFrame({"date": pd.bdate_range("2017-01-02", periods=len(c)).strftime("%Y-%m-%d"),
                      "open": o, "high": h, "low": l, "close": c, "volume": v})
    return d


def finish(d, factor_from=None, factor=1.0):
    d = d.copy()
    m = np.ones(len(d))
    if factor_from is not None:
        m[:factor_from] = factor
    for k in ("open", "high", "low", "close"):
        d["a_" + k] = d[k] * m
    d["money"] = d["close"] * d["volume"]
    return d


def bar(d, i, o, h, l, c, v=None):
    d.loc[i, ["open", "high", "low", "close"]] = [o, h, l, c]
    if v is not None:
        d.loc[i, "volume"] = v


def vcp_df(spike=False):
    c = np.r_[np.linspace(20, 40, 150), np.linspace(40, 52, 20), np.full(10, 50.5),
              [49.5, 51.8, 49.2, 51.6, 51.0], [51.0, 51.4, 51.1, 51.5, 51.3], [54.0]]
    vol = np.r_[np.full(185, 5e6), np.full(5, 1.5e6), [1e7]]
    d = make_df(c, vol=vol)
    bar(d, 190, 51.5, 54.2, 51.4, 54.0)
    if spike:
        d.loc[160, "high"] = 60.0
    return finish(d)


def gap_df(fill_same_day=False):
    c = np.r_[np.linspace(20, 40, 150), np.linspace(40, 45, 30), np.full(5, 45.0),
              [48.0, 48.0, 47.8, 48.2, 48.0], [49.5]]
    vol = np.r_[np.full(185, 5e6), [3e7], np.full(4, 4e6), [1e7]]
    d = make_df(c, vol=vol)
    bar(d, 185, 47.0, 48.5, 44.9 if fill_same_day else 46.8, 48.0)
    for i in range(186, 190):
        bar(d, i, 48.0, 48.4, 47.5, d.at[i, "close"])
    bar(d, 190, 48.0, 49.7, 47.9, 49.5)
    return finish(d)


def platform_df():
    c = np.r_[np.linspace(20, 40, 150), np.linspace(40, 55, 15), [54.0, 53.5, 54.5, 54.0, 54.8], [56.5]]
    vol = np.r_[np.full(150, 5e6), np.full(15, 8e6), np.full(5, 2e6), [4e6]]
    d = make_df(c, vol=vol)
    for i in range(165, 170):
        bar(d, i, d.at[i, "close"], 55.3 if i == 167 else d.at[i, "close"] * 1.004, 52.8 if i == 168 else
            d.at[i, "close"] * 0.996, d.at[i, "close"])
    bar(d, 170, 54.9, 56.7, 54.8, 56.5)
    return finish(d)


def scan(d, version):
    rs = {x: 95.0 for x in d["date"]}
    return S.scan_code("1234", d, version, rs, {}, set())


def last_sig(sigs, d):
    day = d["date"].iloc[-1]
    hit = [s for s in sigs if s["date"] == day]
    return hit[0] if hit else None


def test_vcp_triggers_both_versions():
    d = vcp_df()
    for v in S.VERSIONS:
        s = last_sig(scan(d, v), d)
        assert s is not None and s["pattern"] == "A"
        assert s["base_len"] == (10 if v == "v1" else 30)   # v2：10/15/20 日整理區之前有更高點，延長到 30 日
        assert abs(s["stop_ref"] - d["low"].iloc[185:190].min()) < 1e-9


def test_vcp_fix_requires_true_breakout():
    d = vcp_df(spike=True)
    assert last_sig(scan(d, "v1"), d)["pattern"] == "A"     # 原版：只突破 10 日高點也算
    assert last_sig(scan(d, "v2"), d) is None                # 修正版：前 40 日有更高的高點 → 不算


def test_gap_triggers_and_fix_rejects_same_day_fill():
    d = gap_df()
    for v in S.VERSIONS:
        s = last_sig(scan(d, v), d)
        assert s is not None and s["pattern"] == "C" and s["base_len"] == 4
        assert abs(s["stop_ref"] - 47.5) < 1e-9
    d2 = gap_df(fill_same_day=True)
    assert last_sig(scan(d2, "v1"), d2)["pattern"] == "C"
    assert last_sig(scan(d2, "v2"), d2) is None


def test_platform_triggers():
    d = platform_df()
    s = last_sig(scan(d, "v2"), d)
    assert s is not None and s["pattern"] == "B"
    assert s["stop_ref"] >= 52.8 - 1e-9


def test_rs_below_threshold_rejected():
    d = vcp_df()
    rs = {x: 79.0 for x in d["date"]}
    assert S.scan_code("1234", d, "v2", rs, {}, set()) == []


def test_price_and_turnover_filters_use_raw_values():
    d = vcp_df()
    d[["open", "high", "low", "close"]] /= 6          # 原始價 < 10 元
    d = finish(d.drop(columns=[c for c in d.columns if c.startswith("a_")] + ["money"]))
    assert last_sig(scan(d, "v2"), d) is None


def test_v1_levels_converted_to_adjusted_prices():
    d = vcp_df()
    d = finish(d[["date", "open", "high", "low", "close", "volume"]], factor_from=190, factor=0.9)
    s1 = last_sig(scan(d, "v1"), d)
    # v1 型態在原始價上成立；訊號日的還原價 = 原始價（係數只作用在之前），pivot 換算倍數 1
    assert s1 is not None and abs(s1["close"] - 54.0) < 1e-9
    a = S.build_arrays(d, "v1")
    assert abs(a["mult"][100] - 0.9) < 1e-12


def test_grade_points():
    d = vcp_df()
    s = last_sig(scan(d, "v2"), d)
    assert s["g_極度量縮"] and s["g_極度收斂"] and s["g_領漲股"] and s["g_接近新高"] and s["g_爆量突破"]
    assert not s["g_大盤順風"] and not s["g_籌碼"]
    assert s["score"] == 5 and s["grade"] == "A+"


def test_market_table():
    t = pd.DataFrame({"date": [f"d{i:03d}" for i in range(60)], "close": np.r_[np.linspace(100, 130, 40),
                                                                              np.linspace(130, 100, 20)]})
    m = S.market_table(t)
    assert m["market_up"].iloc[39] and m["tailwind"].iloc[39]
    assert not m["market_up"].iloc[-1] and not m["tailwind"].iloc[-1]


def test_chip_table_three_day_sum():
    rows = []
    for k, (f, t) in enumerate([(-5, 0), (-5, 0), (11, 0), (0, -1), (0, -1), (0, 2)]):
        day = f"2020-01-0{k + 1}"
        rows += [{"date": day, "stock_id": "1234", "name": "Foreign_Investor", "buy": max(f, 0), "sell": max(-f, 0)},
                 {"date": day, "stock_id": "1234", "name": "Investment_Trust", "buy": max(t, 0), "sell": max(-t, 0)},
                 {"date": day, "stock_id": "1234", "name": "Dealer_self", "buy": 100, "sell": 0}]
    c = S.chip_table(pd.DataFrame(rows)).set_index("date")["chip"]
    assert not c["2020-01-02"]                    # 未滿 3 日
    assert c["2020-01-03"]                        # 外資 −5−5+11 > 0
    assert c["2020-01-05"]                        # 外資 11+0+0 > 0
    assert not c["2020-01-06"]                    # 外資 0；投信 −1−1+2 = 0（不是買超）


def test_rs_table_percentile():
    dates = np.array([f"d{i:03d}" for i in range(61)])
    px = {"A": (dates, np.linspace(10, 20, 61)), "B": (dates, np.linspace(10, 11, 61)),
          "C": (dates, np.linspace(10, 9, 61))}
    t = S.rs_table(px).set_index("code")["rs_pct"]
    assert t["A"] == 100 and t["C"] < t["B"] < t["A"]
