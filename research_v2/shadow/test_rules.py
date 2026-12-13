import numpy as np
import pandas as pd

from research_v2.shadow.rules import frames_to_panel, signals_asof
from research_v2.shadow.testkit import dates, frame, trend

N = 300


def market(d, daily=-0.01, n_fall=30):
    c = np.r_[np.full(N - n_fall, 20000.0), 20000 * np.cumprod(np.full(n_fall, 1 + daily))]
    return pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "close": c})


def universe(n=N, d=None):
    d = dates(n) if d is None else d
    up = trend(n, 50, 0.006)              # 強勢上升：位階高、EMA20 上彎、乖離約 +6%
    down = trend(n, 80, -0.006)           # 下跌：EMA20 下彎、乖離約 −6%
    flat = np.full(n, 30.0)
    return {"1101.TW": frame(up, d, spike_at=n - 1), "2330.TW": frame(down, d, spike_at=n - 1),
            "2002.TW": frame(flat, d)}, d


def test_rules_fire_on_matching_stocks():
    f, d = universe()
    asof = d[-1].strftime("%Y-%m-%d")
    s = signals_asof(frames_to_panel(f), market(d), asof)
    got = set(zip(s["rule"], s["code"]))
    assert ("R1C1", "1101") in got
    assert ("R2A", "2330") in got and ("R2B", "2330") in got
    assert not any(c == "2002" for _, c in got) and ("R1C1", "2330") not in got


def test_insufficient_warmup_no_signal():
    f, d = universe(n=200)
    tx = pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "close": np.linspace(20000, 15000, 200)})
    s = signals_asof(frames_to_panel(f), tx, d[-1].strftime("%Y-%m-%d"))
    assert s.empty


def test_no_taiex_only_r1c1():
    f, d = universe()
    s = signals_asof(frames_to_panel(f), None, d[-1].strftime("%Y-%m-%d"))
    assert set(s["rule"]) == {"R1C1"}


def test_yahoo_float_noise_still_fires():
    f, d = universe()
    noisy = {k: v.assign(**{c: v[c] * (1 + 3e-7) + 1e-5 for c in ("Open", "High", "Low", "Close")}) for k, v in f.items()}
    s = signals_asof(frames_to_panel(noisy), market(d), d[-1].strftime("%Y-%m-%d"))
    assert ("R1C1", "1101") in set(zip(s["rule"], s["code"]))


def test_funnel_diagnostics():
    from research_v2.shadow.rules import funnel
    f, d = universe()
    fn = funnel(frames_to_panel(f), d[-1].strftime("%Y-%m-%d"))
    assert fn["stocks"] == 3 and fn["spike_red"] == 2 and fn["final"] == 2
    assert set(fn["flags"]) >= {"NO_TRADE", "OFF_TICK", "EMERGING"} and sum(fn["flags"].values()) == 0


def test_market_wide_zero_volume_day_dropped():
    f, d = universe()
    hol = d[-30]                                                # Yahoo 放了一筆休市日、所有股票量為 0
    f = {k: v.assign(Volume=np.where(v.index == hol, 0.0, v["Volume"])) for k, v in f.items()}
    p = frames_to_panel(f)
    assert hol.strftime("%Y-%m-%d") not in set(p["date"]) and p.attrs["dropped_dates"] == [hol.strftime("%Y-%m-%d")]
    s = signals_asof(p, market(d), d[-1].strftime("%Y-%m-%d"))
    assert ("R1C1", "1101") in set(zip(s["rule"], s["code"]))
