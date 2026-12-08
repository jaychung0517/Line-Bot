import numpy as np
import pandas as pd
import pytest

from research_v2.gg_swing import portfolio as PF
from research_v2.gg_swing.trades import COST_SPEC

DATES = [f"2020-01-{k:02d}" for k in range(1, 31)]


def trade(code, entry_date, exit_date, exit_px, *, entry=100.0, stop=95.0, grade="A", score=3, rs=90.0,
          market_up=True, industry="X", be_date=None):
    R = entry - stop + entry * COST_SPEC.round_trip
    return {"code": code, "entry_date": entry_date, "entry_price": entry, "stop": stop, "R": R, "be_date": be_date,
            "score": score, "grade": grade, "rs_pct": rs, "market_up": market_up, "industry": industry,
            "fills": [(exit_date, 1.0, exit_px, "X")]}


def closes(codes, px=100.0):
    return pd.DataFrame(px, index=DATES, columns=codes)


def test_sizing_and_pnl():
    t = pd.DataFrame([trade("1101", DATES[1], DATES[5], 110.0)])
    nav, done, _ = PF.simulate(t, closes(["1101"]))
    R = t["R"].iloc[0]
    sh = min(int(3000 // R), 600)
    assert done["shares"].iloc[0] == sh
    c = COST_SPEC
    pnl = sh * 110 * (1 - c.fee - c.tax - c.slip) - sh * 100 * (1 + c.fee + c.slip)
    assert done["pnl"].iloc[0] == pytest.approx(pnl)
    assert nav["nav"].iloc[-1] == pytest.approx(300_000 + pnl)


def test_industry_and_position_caps():
    rows = [trade(f"11{k:02d}", DATES[1], DATES[9], 100.0, stop=92.0, industry="X" if k < 3 else f"Y{k}")
            for k in range(7)]
    _, done, skips = PF.simulate(pd.DataFrame(rows), closes([r["code"] for r in rows]))
    assert len(done) == 5
    assert skips["同產業已滿"] == 1 and skips["持股數已滿"] == 1


def test_exposure_cap():
    # 停損很近 → 每檔都到單檔上限 20%（600 股）；總市值上限 80% → 只能 4 檔
    rows = [trade(f"11{k:02d}", DATES[1], DATES[9], 100.0, stop=99.0, industry=f"Y{k}") for k in range(5)]
    _, done, skips = PF.simulate(pd.DataFrame(rows), closes([r["code"] for r in rows]))
    assert len(done) == 4 and skips["總市值上限"] == 1


def test_weak_market_only_aplus_half_risk():
    rows = [trade("1101", DATES[1], DATES[5], 100.0, market_up=False, grade="A"),
            trade("1102", DATES[1], DATES[5], 100.0, market_up=False, grade="A+", score=5, stop=90.0)]
    _, done, skips = PF.simulate(pd.DataFrame(rows), closes(["1101", "1102"]))
    assert skips["大盤弱勢非A+"] == 1
    R = rows[1]["R"]
    assert done["shares"].iloc[0] == int(1500 // R)


def test_open_risk_cap():
    # 每檔風險 1% = 3000；未平倉風險上限 5% = 15000；停損很遠時股數受單檔上限（600 股，風險 600×8=4800）
    rows = [trade(f"12{k:02d}", DATES[1], DATES[9], 100.0, stop=92.0, industry=f"I{k}") for k in range(5)]
    _, done, skips = PF.simulate(pd.DataFrame(rows), closes([r["code"] for r in rows]))
    total_risk = sum(done["shares"] * 8.0)
    assert total_risk <= 15_000 + 1e-6
    assert done["shares"].iloc[:3].tolist() == [int(3000 // rows[0]["R"])] * 3


def test_tier_state_machine():
    t = PF._Tier()
    for _ in range(5):
        t.on_close_trade(-1.0)
    t.update(0.02)
    assert PF.LEVELS[t.level] == "防守"
    for _ in range(3):
        t.on_close_trade(-1.0)
    t.update(0.02)
    assert PF.LEVELS[t.level] == "停手"
    for _ in range(PF.HALT_DAYS):
        t.update(0.02)
    assert PF.LEVELS[t.level] == "防守"
    t.on_close_trade(1.0); t.on_close_trade(1.0)
    t.update(0.02)
    assert PF.LEVELS[t.level] == "警戒"          # 一次只升一級
    t.update(0.02)
    assert PF.LEVELS[t.level] == "正常"


def test_tier_drawdown_levels():
    t = PF._Tier()
    t.update(0.06)
    assert PF.LEVELS[t.level] == "警戒"
    t.update(0.12)
    assert PF.LEVELS[t.level] == "防守"
    t.update(0.03)                                 # 回撤改善但最近 3 筆沒有 2 筆獲利 → 不升級
    assert PF.LEVELS[t.level] == "防守"


def test_metrics():
    nav = pd.DataFrame({"date": ["2020-01-01", "2020-07-01", "2021-01-01"], "nav": [100.0, 80.0, 121.0],
                        "mv": [0.0, 40.0, 60.5]})
    m = PF.metrics(nav)
    assert m["mdd"] == pytest.approx(-0.2)
    assert m["cagr"] == pytest.approx(0.21, abs=0.002)
