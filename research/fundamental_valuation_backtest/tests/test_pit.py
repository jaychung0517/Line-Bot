"""時點正確性測試。

1. 可使用日規則（月營收、IFRS／舊制財報、遇假日順延）
2. 偷看未來注入測試：把評估日之後的資料改掉，評估日的指標必須完全不變
3. 隨機抽 20 個（股票, 評估日），所有輸入資料的日期都不晚於可使用日、評估日
   （合成資料一定跑；若設定 FVB_PANEL 指向真實面板，也對真實資料抽樣）
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from research.fundamental_valuation_backtest.src import features as F
from research.fundamental_valuation_backtest.src import fetch, pit

CFG = fetch.load_config()
PIT = CFG["pit"]


def cal_bdays(start="2004-01-01", end="2026-12-31", holidays=()):
    d = pd.bdate_range(start, end)
    return d[~d.isin(pd.to_datetime(list(holidays)))]


# ------------------------------------------------------------------ 1. 規則
def test_revenue_available_next_month_11th_and_holiday_roll():
    cal = cal_bdays(holidays=["2024-01-11"])
    a = pit.revenue_available(pd.Series([2023, 2024]), pd.Series([12, 5]), cal)
    assert a[0] == pd.Timestamp("2024-01-12")          # 11 日休市順延
    assert a[1] == pd.Timestamp("2024-06-11")


def test_report_available_by_era():
    cal = cal_bdays()
    ends = pd.Series(["2012-03-31", "2012-06-30", "2012-09-30", "2012-12-31",
                      "2013-03-31", "2013-06-30", "2013-09-30", "2013-12-31"])
    got = pit.report_available(ends, cal, PIT)
    exp = ["2012-05-01", "2012-09-03", "2012-11-01", "2013-05-01",     # 舊制（9/1 週六 → 9/3）
           "2013-05-16", "2013-08-15", "2013-11-15", "2014-04-01"]     # IFRS
    assert list(got) == list(pd.to_datetime(exp))


def test_extra_lag_sensitivity():
    cal = cal_bdays()
    got = pit.report_available(pd.Series(["2020-03-31"]), cal, PIT, extra_lag_days=30)
    assert got[0] == pd.Timestamp("2020-06-15")


def test_evaluation_dates_include_revenue_and_report_days():
    cal = cal_bdays()
    ev = pit.evaluation_dates(cal, "2014-01-01", "2014-12-31", PIT)
    ds = set(ev["date"].dt.strftime("%Y-%m-%d"))
    assert {"2014-01-13", "2014-04-01", "2014-05-16", "2014-08-15", "2014-11-17"} <= ds   # 1/11 週六 → 1/13
    assert ev["date"].is_monotonic_increasing


# ------------------------------------------------------------------ 合成資料
def synth_stock(sid="9999", seed=0, start="2005-01-01", end="2026-06-30"):
    rng = np.random.default_rng(seed)
    cal = cal_bdays(start, end)
    close = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, len(cal))))
    price = pd.DataFrame({"date": cal.strftime("%Y-%m-%d"), "stock_id": sid, "close": close})
    months = pd.period_range("2004-01", end, freq="M")
    rev = 1e9 * np.exp(np.cumsum(rng.normal(0.005, 0.05, len(months))))
    mr = pd.DataFrame({"stock_id": sid, "revenue_year": months.year, "revenue_month": months.month, "revenue": rev,
                       "date": (months + 1).to_timestamp().strftime("%Y-%m-%d")})
    qs = pd.period_range("2004Q1", pd.Period(end, "Q") - 1, freq="Q")
    rows = []
    for q in qs:
        r = mr[(mr.revenue_year == q.year) & (((mr.revenue_month - 1) // 3 + 1) == q.quarter)]["revenue"].sum()
        gm, nm = 0.3 + rng.normal(0, 0.02), 0.1 + rng.normal(0, 0.02)
        d = q.end_time.strftime("%Y-%m-%d")
        t = "EquityAttributableToOwnersOfParent" if q.year >= 2013 else "NetIncome"
        rows += [(d, sid, "Revenue", r), (d, sid, "GrossProfit", r * gm), (d, sid, t, r * nm), (d, sid, "EPS", r * nm / 1e8)]
    inc = pd.DataFrame(rows, columns=["date", "stock_id", "type", "value"])
    sh = pd.DataFrame({"date": ["2005-01-03", "2015-07-01"], "stock_id": sid, "shares_issued": [1e8, 1.1e8]})
    return {"price": price, "month_revenue": mr, "income": inc, "shares": sh}, cal


def features_for(panel, cal, ev):
    out = []
    for v in ("A", "B"):
        mf = F.monthly_features(panel["month_revenue"], cal)
        qf = F.quarterly_features(panel["income"], cal, PIT)
        out.append(F.stock_features(panel["price"], mf, qf, panel["shares"], ev, v))
    return out


# ------------------------------------------------------------------ 2. 偷看未來注入
@pytest.mark.parametrize("cut", ["2012-08-20", "2016-05-16", "2021-01-11"])
def test_future_tampering_does_not_change_past_features(cut):
    panel, cal = synth_stock()
    ev = pit.evaluation_dates(cal, "2010-01-01", "2026-06-30", PIT)["date"]
    base = features_for(panel, cal, ev)
    cutd = pd.Timestamp(cut)
    tam = {k: v.copy() for k, v in panel.items()}
    # 竄改「在 cut 當天還不能使用」的資料
    mf_av = pit.revenue_available(tam["month_revenue"]["revenue_year"], tam["month_revenue"]["revenue_month"], cal)
    tam["month_revenue"].loc[np.asarray(mf_av > cutd), "revenue"] *= 10
    q_av = pit.report_available(tam["income"]["date"], cal, PIT)
    tam["income"].loc[np.asarray(q_av > cutd), "value"] *= -3
    tam["price"].loc[pd.to_datetime(tam["price"]["date"]) > cutd, "close"] *= 5
    tam["shares"].loc[pd.to_datetime(tam["shares"]["date"]) >= cutd, "shares_issued"] *= 7
    after = features_for(tam, cal, ev)
    cols = ["close", "eps_A", "eps_B", "eps", "pe_p25", "pe_p50", "pe_p80", "rev3m_yoy", "mom_yoy", "ttm_nm", "gm_chg",
            "target_price", "neg_yoy_streak"]
    for b, a in zip(base, after):
        bb, aa = b[b["date"] <= cutd].set_index("date")[cols], a[a["date"] <= cutd].set_index("date")[cols]
        pd.testing.assert_frame_equal(bb, aa)
        # 反向檢查：cut 之後確實有改變（避免測試空轉）
        assert not b[b["date"] > cutd]["eps"].equals(a[a["date"] > cutd]["eps"])


# ------------------------------------------------------------------ 3. 抽樣檢查輸入日期
def check_sources(f: pd.DataFrame, n=20, seed=1):
    s = f.dropna(subset=["rev_avail", "q_avail"]).sample(n=min(n, len(f)), random_state=seed)
    for _, r in s.iterrows():
        d = r["date"]
        assert r["rev_avail"] <= d
        # 第 M 月營收 → 不早於 M+1 月 11 日
        y, m = int(r["rev_year"]), int(r["rev_month"])
        assert r["rev_avail"] >= pd.Timestamp(year=y + (m == 12), month=m % 12 + 1, day=11)
        assert r["q_avail"] <= d
        pe = r["period_end"]
        rule = PIT["financial_report"]["ifrs" if pe >= pd.Timestamp("2013-01-01") else "pre_ifrs"]
        assert r["q_avail"] >= pit._rule_date(pe, rule[f"Q{(pe.month - 1) // 3 + 1}"])
        if pd.notna(r["shares_date"]):
            assert r["shares_date"] < d
        if pd.notna(r["pe_last"]):
            assert r["pe_last"] < d and r["pe_first"] >= d - pd.DateOffset(years=5)
    return len(s)


def test_random_20_samples_synthetic():
    panel, cal = synth_stock()
    ev = pit.evaluation_dates(cal, "2010-01-01", "2026-06-30", PIT)["date"]
    assert check_sources(features_for(panel, cal, ev)[0]) == 20


@pytest.mark.skipif(not os.environ.get("FVB_PANEL"), reason="未設定 FVB_PANEL（真實面板）")
def test_random_20_samples_real_panel():
    panel = pit.load_panel(Path(os.environ["FVB_PANEL"]))
    cal = pit.trading_calendar(panel, CFG["fetch"]["end_date"])
    ev = pit.evaluation_dates(cal, CFG["period"]["backtest_start"], CFG["fetch"]["end_date"], PIT)["date"]
    rng = np.random.default_rng(7)
    ids = sorted(set(panel["month_revenue"]["stock_id"]))
    ids = list(rng.choice(ids, size=min(30, len(ids)), replace=False))
    f = F.compute_features(panel, cal, ev, CFG, stock_ids=ids)
    assert check_sources(f, n=20, seed=7) == 20
