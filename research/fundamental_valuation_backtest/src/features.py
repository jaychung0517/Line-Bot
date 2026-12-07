"""第 3 節指標：只用評估日當時已可使用的資料。

流程（逐檔計算，記憶體友善）
1. 月營收序列 → TTM 營收、近 3 月營收、近 3 月年增率、單月年增率、單月年增率連續為負月數；每列附可使用日。
2. 季財報序列 → TTM 營收（季）、TTM 毛利、TTM 歸屬母公司淨利 → TTM 淨利率、TTM 毛利率、毛利率變化（前移 4 季）；附可使用日。
3. 已發行股數（變動日序列）。
4. 每個交易日 t：以「可使用日 <= t」的最新月營收與財報、t 之前的股數，算出預估 EPS（A：TTM；B：近 3 月年化）
   → 每日本益比 = 原始收盤價 ÷ 預估 EPS（EPS <= 0 不計）。歷史本益比區間與預估 EPS 用同一定義（R3）。
5. 每個評估日 d：本益比區間取 [d − 5 年, d) 的每日本益比（不含 d），至少需涵蓋 3 年。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .pit import report_available, revenue_available

NI_PARENT_TYPES = ("EquityAttributableToOwnersOfParent", "NetIncome")   # IFRS 優先用歸屬母公司；舊制只有 NetIncome


def ns(x) -> pd.Series:
    """日期統一成 datetime64[ns]（pandas 不同來源解析精度可能不同，合併時必須一致）。"""
    return pd.to_datetime(x).astype("datetime64[ns]")


# ------------------------------------------------------------------ 月營收
def monthly_features(mr: pd.DataFrame, cal: pd.DatetimeIndex, day: int = 11) -> pd.DataFrame:
    """輸入單一或多檔月營收；輸出每檔每月指標與可使用日 avail。"""
    out = []
    for sid, g in mr.groupby("stock_id", sort=False):
        g = g.assign(k=g["revenue_year"].astype(int) * 12 + g["revenue_month"].astype(int) - 1)
        g = g.drop_duplicates("k", keep="last").set_index("k").sort_index()
        full = g.reindex(range(g.index.min(), g.index.max() + 1))
        rev = full["revenue"].astype(float).where(lambda s: s > 0)
        f = pd.DataFrame(index=full.index)
        f["revenue"] = rev
        f["ttm_rev"] = rev.rolling(12, min_periods=12).sum()
        f["rev3m"] = rev.rolling(3, min_periods=3).sum()
        f["rev3m_yoy"] = f["rev3m"] / f["rev3m"].shift(12) - 1
        f["mom_yoy"] = rev / rev.shift(12) - 1
        neg = (f["mom_yoy"] < 0).astype(int)
        f["neg_yoy_streak"] = neg.groupby((neg == 0).cumsum()).cumsum()
        f = f[rev.notna()]
        f["stock_id"] = sid
        f["rev_year"] = f.index // 12
        f["rev_month"] = f.index % 12 + 1
        out.append(f.reset_index(drop=True))
    if not out:
        return pd.DataFrame()
    df = pd.concat(out, ignore_index=True)
    df["rev_avail"] = revenue_available(df["rev_year"], df["rev_month"], cal, day)
    return df.dropna(subset=["rev_avail"])


# ------------------------------------------------------------------ 季財報
def income_wide(inc: pd.DataFrame) -> pd.DataFrame:
    keep = inc[inc["type"].isin(["Revenue", "GrossProfit", "EPS", *NI_PARENT_TYPES])]
    w = keep.pivot_table(index=["stock_id", "date"], columns="type", values="value", aggfunc="last").reset_index()
    ni = pd.Series(np.nan, index=w.index)
    for t in NI_PARENT_TYPES:          # 依序補值：先歸屬母公司，再 NetIncome
        if t in w:
            ni = ni.fillna(w[t])
    w["ni_parent"] = ni
    for c in ("Revenue", "GrossProfit", "EPS"):
        if c not in w:
            w[c] = np.nan
    return w[["stock_id", "date", "Revenue", "GrossProfit", "ni_parent", "EPS"]]


def quarterly_features(inc: pd.DataFrame, cal: pd.DatetimeIndex, pit_cfg: dict, extra_lag_days: int = 0) -> pd.DataFrame:
    w = income_wide(inc)
    out = []
    for sid, g in w.groupby("stock_id", sort=False):
        pe = pd.to_datetime(g["date"])
        g = g.assign(k=pe.dt.year * 4 + (pe.dt.month - 1) // 3).drop_duplicates("k", keep="last").set_index("k").sort_index()
        full = g.reindex(range(g.index.min(), g.index.max() + 1))
        f = pd.DataFrame(index=full.index)
        rev_q = full["Revenue"].astype(float)
        f["ttm_rev_q"] = rev_q.rolling(4, min_periods=4).sum()
        f["ttm_gp"] = full["GrossProfit"].astype(float).rolling(4, min_periods=4).sum()
        f["ttm_ni"] = full["ni_parent"].astype(float).rolling(4, min_periods=4).sum()
        f["ttm_eps_reported"] = full["EPS"].astype(float).rolling(4, min_periods=4).sum()
        pos = f["ttm_rev_q"] > 0
        f["ttm_nm"] = (f["ttm_ni"] / f["ttm_rev_q"]).where(pos)
        f["ttm_gm"] = (f["ttm_gp"] / f["ttm_rev_q"]).where(pos)
        f["gm_chg"] = f["ttm_gm"] - f["ttm_gm"].shift(4)
        f = f[full["Revenue"].notna()]
        f["stock_id"] = sid
        y, q = f.index // 4, f.index % 4
        pe_ = pd.to_datetime(pd.DataFrame({"year": np.asarray(y), "month": np.asarray(q) * 3 + 3, "day": 1}))
        f["period_end"] = (pe_ + pd.offsets.MonthEnd(0)).values
        out.append(f.reset_index(drop=True))
    if not out:
        return pd.DataFrame()
    df = pd.concat(out, ignore_index=True)
    df["q_avail"] = report_available(df["period_end"], cal, pit_cfg, extra_lag_days)
    return df.dropna(subset=["q_avail"])


# ------------------------------------------------------------------ 每日序列（逐檔）
def daily_eps(price: pd.DataFrame, mf: pd.DataFrame, qf: pd.DataFrame, sh: pd.DataFrame) -> pd.DataFrame:
    """單一股票：每個交易日 as-of 合併當時可用的月營收、財報、股數，算預估 EPS 與本益比。"""
    px = price[["date", "close"]].copy()
    px["date"] = ns(px["date"])
    px = px.sort_values("date")
    m = mf.sort_values("rev_avail")[["rev_avail", "rev_year", "rev_month", "ttm_rev", "rev3m", "rev3m_yoy",
                                     "mom_yoy", "neg_yoy_streak"]]
    q = qf.sort_values("q_avail")[["q_avail", "period_end", "ttm_nm", "ttm_gm", "gm_chg", "ttm_ni", "ttm_eps_reported"]]
    m = m.assign(rev_avail=ns(m["rev_avail"]))
    q = q.assign(q_avail=ns(q["q_avail"]))
    d = pd.merge_asof(px, m, left_on="date", right_on="rev_avail", direction="backward")
    d = pd.merge_asof(d, q, left_on="date", right_on="q_avail", direction="backward")
    s = sh[["date", "shares_issued"]].rename(columns={"date": "shares_date"}).copy()
    s["shares_date"] = ns(s["shares_date"])
    s = s.sort_values("shares_date")
    d = pd.merge_asof(d, s, left_on="date", right_on="shares_date", direction="backward", allow_exact_matches=False)
    shares = d["shares_issued"].where(d["shares_issued"] > 0)
    d["eps_A"] = d["ttm_rev"] * d["ttm_nm"] / shares
    d["eps_B"] = d["rev3m"] * 4 * d["ttm_nm"] / shares
    for v in ("A", "B"):
        e = d[f"eps_{v}"]
        d[f"pe_{v}"] = (d["close"] / e).where((e > 0) & (d["close"] > 0))
    return d


def pe_bands(d: pd.DataFrame, eval_dates: pd.DatetimeIndex, version: str, pct=(25, 50, 80),
             lookback_years: int = 5, min_years: int = 3, min_valid: int = 375) -> pd.DataFrame:
    """評估日 d 的本益比百分位：取 [d − lookback, d) 的每日本益比（排除負值與空值）；
    需最早有效本益比 <= d − min_years，且有效天數 >= min_valid，否則為空值。"""
    dates = d["date"].values
    pe = d[f"pe_{version}"].values
    valid = ~np.isnan(pe)
    vdates, vpe = dates[valid], pe[valid]
    rows = []
    for ed in eval_dates:
        lo = np.datetime64(ed - pd.DateOffset(years=lookback_years))
        i0, i1 = np.searchsorted(vdates, lo, "left"), np.searchsorted(vdates, np.datetime64(ed), "left")
        x = vpe[i0:i1]
        ok = (len(vdates) > 0 and vdates[0] <= np.datetime64(ed - pd.DateOffset(years=min_years))
              and len(x) >= min_valid)
        vals = np.percentile(x, pct) if ok else [np.nan] * len(pct)
        rows.append([ed, *vals, len(x), vdates[i0] if i1 > i0 else np.datetime64("NaT", "ns"),
                     vdates[i1 - 1] if i1 > i0 else np.datetime64("NaT", "ns")])
    cols = ["date", *[f"pe_p{p}" for p in pct], "pe_n", "pe_first", "pe_last"]
    return pd.DataFrame(rows, columns=cols)


def stock_features(price, mf, qf, sh, eval_dates, version="A", pct=(25, 50, 80),
                   lookback_years=5, min_years=3, min_valid=375) -> pd.DataFrame:
    """單一股票在各評估日的全部指標（含每個輸入資料的日期，供時點測試）。"""
    d = daily_eps(price, mf, qf, sh)
    ev = pd.DatetimeIndex(ns(pd.Series(eval_dates)))
    ev = ev[(ev >= d["date"].min()) & (ev <= d["date"].max())]
    if len(ev) == 0:
        return pd.DataFrame()
    bands = pe_bands(d, ev, version, pct, lookback_years, min_years, min_valid)
    at = d[d["date"].isin(ev)].copy()
    at = at.merge(bands, on="date", how="left")
    at["eps"] = at[f"eps_{version}"]
    p_lo, p_mid, p_hi = (f"pe_p{p}" for p in pct)
    at["fair_price"] = at["eps"] * at[p_mid]
    at["target_price"] = at["eps"] * at[p_hi]
    at["fwd_pe"] = (at["close"] / at["eps"]).where(at["eps"] > 0)
    at["upside"] = at["target_price"] / at["close"] - 1
    at["eps_version"] = version
    return at


def compute_features(panel: dict, cal: pd.DatetimeIndex, eval_dates, cfg: dict, version: str | None = None,
                     extra_lag_days: int = 0, stock_ids=None, board_start: dict | None = None) -> pd.DataFrame:
    """board_start：{代號: 上市櫃起始日}，之前（興櫃）的股價不用於本益比歷史與評估。"""
    fcfg, ucfg, pcfg = cfg["features"], cfg["universe"], cfg["pit"]
    version = version or fcfg["eps_version"]
    mr, inc, sh, px = panel["month_revenue"], panel["income"], panel["shares"], panel["price"]
    ids = sorted(set(mr["stock_id"]) & set(inc["stock_id"]) & set(px["stock_id"]))
    if stock_ids is not None:
        ids = [i for i in ids if i in set(stock_ids)]
    mr_g, inc_g, sh_g, px_g = (x.groupby("stock_id") for x in (mr, inc, sh, px))
    sh_ids = set(sh["stock_id"])
    out = []
    for sid in ids:
        if sid not in sh_ids:
            continue
        mf = monthly_features(mr_g.get_group(sid), cal, pcfg["month_revenue_day"])
        qf = quarterly_features(inc_g.get_group(sid), cal, pcfg, extra_lag_days)
        if mf.empty or qf.empty:
            continue
        p = px_g.get_group(sid)
        if board_start and pd.notna(board_start.get(sid)):
            p = p[ns(p["date"]) >= board_start[sid]]
            if p.empty:
                continue
        f = stock_features(p, mf, qf, sh_g.get_group(sid), eval_dates, version,
                           tuple(fcfg["pe_percentiles"]), ucfg["pe_lookback_years"], fcfg["pe_min_history_years"],
                           fcfg.get("pe_min_valid_days", 375))
        if not f.empty:
            f["stock_id"] = sid
            out.append(f)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


# ------------------------------------------------------------------ 籌碼面（選用條件 F1／F4／F5）
def chip_features(panel: dict, cal: pd.DatetimeIndex, eval_dates, ccfg: dict) -> pd.DataFrame:
    """評估日 d 的籌碼指標，只用 d 的前 data_lag_days 個交易日（含）以前的資料。
    foreign_20d：外資持股股數 20 日變化 ÷ 已發行股數（Shareholding，2005 起）
    trust_20d  ：投信 20 日買賣超 ÷ 已發行股數（三大法人，inst_start 起；之前 trust_avail = False）
    margin_20d ：融資餘額（張×1000）20 日變化 ÷ 已發行股數"""
    L, lag = int(ccfg["lookback_days"]), int(ccfg["data_lag_days"])
    cal = pd.DatetimeIndex(cal)
    ev = pd.DatetimeIndex(pd.to_datetime(pd.Series(eval_dates)).values)

    def piv(df, col, fill=None):
        x = df.assign(date=pd.to_datetime(df["date"]).astype("datetime64[ns]"))
        p = x.pivot_table(index="date", columns="stock_id", values=col, aggfunc="last").reindex(cal)
        return p.ffill() if fill is None else p.fillna(fill)

    def at_eval(p, name):
        p = p.shift(lag).reindex(ev)
        p.index.name = "date"
        return p.stack(future_stack=True).rename(name)

    out = []
    if "shares" not in panel:
        return pd.DataFrame(columns=["stock_id", "date"])
    sh = piv(panel["shares"], "shares_issued")
    if "foreign" in panel:
        fs = piv(panel["foreign"], "foreign_shares")
        out.append(at_eval((fs - fs.shift(L)) / sh.reindex(columns=fs.columns), "foreign_20d"))
    if "inst" in panel:
        x = panel["inst"]
        x = x[x["name"].astype(str) == "Investment_Trust"]
        x = x.assign(net=x["buy"] - x["sell"])
        x = x.groupby(["stock_id", "date"], as_index=False)["net"].sum()
        tr = piv(x, "net", fill=0.0).reindex(columns=sh.columns, fill_value=0.0).rolling(L).sum()
        start = pd.Timestamp(ccfg["inst_start"])
        pos = np.arange(len(cal)) - lag - (L - 1)              # 評估日用到的最早一天
        early = (pos < 0) | (cal[np.clip(pos, 0, None)] < start)
        tr.loc[early] = np.nan
        out.append(at_eval(tr / sh, "trust_20d"))
        av = pd.Series(~early, index=cal).shift(lag, fill_value=False).reindex(ev)
    if "margin" in panel:
        mb = piv(panel["margin"], "margin_bal") * 1000.0
        out.append(at_eval((mb - mb.shift(L)) / sh.reindex(columns=mb.columns), "margin_20d"))
    if not out:
        return pd.DataFrame(columns=["stock_id", "date"])
    df = pd.concat(out, axis=1).reset_index()
    if "inst" in panel:
        df["trust_avail"] = df["date"].map(av).astype(bool)
    return df
