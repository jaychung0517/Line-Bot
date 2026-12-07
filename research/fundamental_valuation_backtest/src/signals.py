"""進場條件與排序（第 4 節）。

進場（全部成立）：預估 EPS > 0 且 TTM 淨利率 > 0；預估本益比 <= 本益比中位數；近 3 月營收年增率 >= 門檻；
毛利率變化 >= -1 個百分點；（選用）F1 外資 20 日持股增加 > 0、F2 收盤 > 60 日均線、F3 收盤 > EMA21、F4 投信 20 日買超 > 0、F5 融資餘額 20 日未增加。

排序：潛在漲幅、近 3 月營收年增率、毛利率變化 三項的百分位排名等權平均。
- entry_score：只在「符合進場條件」的股票之間排名（取前 N 名進場）。
- univ_rank：在「股票池＋目前持股」全部有完整三項指標的股票之間排名（X0 出場：掉出前 3N 名）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RANK_COLS = ("upside", "rev3m_yoy", "gm_chg")


def composite(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float)
    return pd.concat([df[c].rank(pct=True) for c in RANK_COLS], axis=1).mean(axis=1)


def qualifies(f: pd.DataFrame, ecfg: dict) -> pd.Series:
    q = (f["eps"] > 0) & (f["ttm_nm"] > 0)
    q &= f["fwd_pe"] <= f["pe_p50"]
    q &= f["rev3m_yoy"] >= ecfg["rev3m_yoy_min"]
    q &= f["gm_chg"] >= ecfg["gm_change_min"]
    opt = ecfg.get("optional_filter")
    if opt == "F1":
        q &= f["foreign_20d"] > 0
    elif opt == "F2":
        q &= f["above_ma60"].astype(bool)
    elif opt == "F3":
        q &= f["above_ema21"].astype(bool)
    elif opt == "F4":                       # 投信 20 日買超 > 0；2012-05 前無資料 → 不套用
        q &= (~f["trust_avail"].astype(bool)) | (f["trust_20d"] > 0)
    elif opt == "F5":                       # 融資餘額 20 日未增加；無融資資料（不能融資）→ 通過
        q &= ~(f["margin_20d"] > 0)
    return q.fillna(False)


def rank_day(f: pd.DataFrame, eligible: set, held: set, ecfg: dict) -> pd.DataFrame:
    """f：某評估日全部股票的指標。回傳加上 qualifies、entry_score、univ_rank 的表（index = stock_id）。"""
    f = f.set_index("stock_id")
    pool = f[f.index.isin(eligible | held)].dropna(subset=list(RANK_COLS))
    pool = pool.assign(univ_score=composite(pool))
    pool["univ_rank"] = pool["univ_score"].rank(ascending=False, method="first")
    q = qualifies(pool, ecfg) & pool.index.isin(eligible)
    pool["qualifies"] = q
    pool["entry_score"] = np.nan
    if q.any():
        pool.loc[q, "entry_score"] = composite(pool[q])
    return pool
