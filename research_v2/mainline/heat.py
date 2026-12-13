"""主線 V2：產業熱度三定義（規格 §4.3(5)），事件日 T 一律取 T−1 的值。

  S(g,d)  = 產業 g 有效個股成交值合計 ÷ 同市場有效普通股成交值合計（上市、上櫃分開）
  A 資金集中  heat_a = S(g,T−1) ÷ median(S(g,T−61..T−2))，需 60 個前期值
  B 相對強度  heat_b_vw／heat_b_ew = 產業近 20 日報酬（成交值加權／等權）− 大盤近 20 日報酬，截至 T−1（單位 %）
  C 族群共振  heat_c_n = T−5..T−1 同產業發生（流動性）爆量紅 K 的不同股票數；heat_c_ratio = ÷ 產業有效家數
產業有效個股 <5 檔的日子為 NaN（分段為 UNKNOWN），不補 0。
"""
import numpy as np
import pandas as pd

MIN_MEMBERS = 5


def industry_heat(adj: pd.DataFrame, industry: pd.DataFrame, events: pd.DataFrame,
                  mkt: pd.DataFrame | None = None) -> pd.DataFrame:
    """回傳 (industry, market, date) 為鍵、值為「截至該日」的熱度；attach_heat 再位移到 T。"""
    p = adj[["code", "date", "money", "a_close", "close"]].merge(industry, on="code", how="inner")
    p = p[p["market"].isin(["twse", "tpex"])].copy()
    p["valid"] = (p["money"] > 0) & p["a_close"].notna()
    p["m"] = p["money"].where(p["valid"], 0).astype(float)
    # 熱度 B 用「價格報酬」（不含息），與加權價格指數一致；|報酬| > 10.5%（減資、分割等）視為缺值
    raw = p["close"].where(p["a_close"].notna())
    p["ret"] = raw.groupby(p["code"], sort=False).pct_change(fill_method=None)
    p.loc[p["ret"].abs() > 0.105, "ret"] = np.nan
    p["w"] = p.groupby("code", sort=False)["m"].shift(1)
    p["ret_ok"] = p["ret"].notna() & (p["w"] > 0)
    tot = p.groupby(["market", "date"])["m"].sum().rename("tot")
    p["r_ok"] = p["ret"].where(p["ret_ok"], 0.0)
    p["c_ok"] = p["ret_ok"].astype(float)
    p["rw"] = p["r_ok"] * p["w"].where(p["ret_ok"], 0.0)
    p["w_ok"] = p["w"].where(p["ret_ok"], 0.0)
    h = p.groupby(["industry", "market", "date"]).agg(m=("m", "sum"), n=("valid", "sum"), rs=("r_ok", "sum"),
                                                      rc=("c_ok", "sum"), rw=("rw", "sum"), ws=("w_ok", "sum")).reset_index()
    h["ew"] = (h["rs"] / h["rc"]).where(h["rc"] > 0)
    h["vw"] = (h["rw"] / h["ws"]).where(h["ws"] > 0)
    h = h.merge(tot.reset_index(), on=["market", "date"])
    h = h.sort_values(["industry", "market", "date"]).reset_index(drop=True)
    ok = h["n"] >= MIN_MEMBERS
    h["S"] = (h["m"] / h["tot"]).where(ok)
    g = h.groupby(["industry", "market"], sort=False)
    med = g["S"].transform(lambda s: s.shift(1).rolling(60, min_periods=60).median())
    h["heat_a"] = h["S"] / med
    for k in ("ew", "vw"):
        lg = np.log1p(h[k].where(ok))
        h["r20_" + k] = np.expm1(lg.groupby([h["industry"], h["market"]], sort=False)
                                 .transform(lambda s: s.rolling(20, min_periods=20).sum())) * 100
    if mkt is not None:
        m20 = mkt.set_index("date")["mkt_ret20_t"]
        h["heat_b_ew"] = h["r20_ew"] - h["date"].map(m20)
        h["heat_b_vw"] = h["r20_vw"] - h["date"].map(m20)
    else:
        h["heat_b_ew"] = h["heat_b_vw"] = np.nan
    # C：當日事件家數，再滾動 5 日（不同股票）
    e = events[["code", "date"]].merge(industry, on="code", how="inner")
    cnt = e.groupby(["industry", "market", "date"])["code"].nunique().rename("ev").reset_index()
    h = h.merge(cnt, on=["industry", "market", "date"], how="left")
    h["ev"] = h["ev"].fillna(0)
    h["heat_c_n"] = h.groupby(["industry", "market"], sort=False)["ev"].transform(
        lambda s: s.rolling(5, min_periods=1).sum()).where(ok)
    h["heat_c_ratio"] = h["heat_c_n"] / h["n"].where(ok)
    return h[["industry", "market", "date", "n", "S", "heat_a", "heat_b_ew", "heat_b_vw", "heat_c_n", "heat_c_ratio"]]


def attach_heat(events: pd.DataFrame, heat: pd.DataFrame, industry: pd.DataFrame) -> pd.DataFrame:
    """事件 T 取同產業同市場「T 之前最近一個交易日」的熱度，並加分段欄。"""
    cal = np.array(sorted(heat["date"].unique()))
    out = events.reset_index(drop=True).merge(industry, on="code", how="left")
    pos = np.searchsorted(cal, out["date"].to_numpy()) - 1
    out["heat_date"] = np.where(pos >= 0, cal[np.clip(pos, 0, None)], None)
    cols = ["heat_a", "heat_b_ew", "heat_b_vw", "heat_c_n", "heat_c_ratio"]
    out = out.merge(heat[["industry", "market", "date"] + cols].rename(columns={"date": "heat_date"}),
                    on=["industry", "market", "heat_date"], how="left")
    inf = np.inf
    out["heat_a_b"] = pd.cut(out["heat_a"], [-inf, 0.8, 1.2, 1.5, inf], right=False,
                             labels=["<0.8", "0.8-1.2", "1.2-1.5", ">=1.5"]).astype(object).fillna("UNKNOWN")
    out["heat_c_nb"] = pd.cut(out["heat_c_n"], [-inf, 0.5, 1.5, 3.5, inf],
                             labels=["0", "1", "2-3", ">=4"]).astype(object).fillna("UNKNOWN")
    return out


def bucket_heat_b(df: pd.DataFrame, col: str = "heat_b_vw") -> pd.Series:
    """全期五分位（規格指定）；缺值為 UNKNOWN。"""
    if df[col].notna().sum() < 5:
        return pd.Series("UNKNOWN", index=df.index, dtype=object)
    q = pd.qcut(df[col], 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"])
    return q.astype(object).fillna("UNKNOWN")
