"""基準（第 8 節）
1. 0050 含息總報酬：第一天開盤買進（扣手續費＋滑價），除息、分割以 FinMind 結果表調整股數，長期持有
2. 加權股價報酬指數（TAIEX TotalReturnIndex）、櫃買報酬指數（TPEx）
3. 等權全股票池：每月營收評估日，股票池內全部股票等權重新平衡（還原價，未扣成本，報告註明）
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .corporate import dividend_factors_from_finmind
from .engine import Costs, build_etf


def etf_factors(panel: dict, sid: str = "0050") -> pd.DataFrame:
    parts = []
    k = next((k for k in panel if k.startswith(f"TaiwanStockDividendResult__{sid}")), None)
    if k:
        parts.append(dividend_factors_from_finmind(panel[k]))
    for k in panel:
        if k.startswith("TaiwanStockSplitPrice"):
            s = panel[k][panel[k]["stock_id"] == sid]
            if len(s):
                parts.append(pd.DataFrame({"stock_id": sid, "date": pd.to_datetime(s["date"]),
                                           "factor": s["after_price"] / s["before_price"]}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["stock_id", "date", "factor"])


def etf_price(panel: dict, sid: str = "0050") -> pd.DataFrame:
    """0050 股價在打包時與個股一起併入 price.parquet。"""
    p = panel["price"]
    return p[p["stock_id"] == sid]


def bench_0050(panel: dict, cal: pd.DatetimeIndex, start: str, end: str, capital: float, costs_cfg: dict) -> pd.Series:
    etf = build_etf(etf_price(panel), etf_factors(panel), cal)
    d = cal[(cal >= pd.Timestamp(start)) & (cal <= pd.Timestamp(end))]
    i0 = cal.get_loc(d[0])
    q, _, spend = Costs(costs_cfg).buy(etf.open[i0], capital, False)
    cash = capital - spend
    vals = []
    for t in range(i0, i0 + len(d)):
        if t > i0 and etf.factor[t] != 1.0:
            q /= etf.factor[t]
        vals.append(cash + q * etf.close_ff[t])
    return pd.Series(vals, index=d, name="0050 含息")


def bench_index(panel: dict, sid: str, cal: pd.DatetimeIndex, start: str, end: str, capital: float) -> pd.Series:
    k = next(k for k in panel if k.startswith(f"TaiwanStockTotalReturnIndex__{sid}"))
    s = panel[k].assign(date=lambda x: pd.to_datetime(x["date"])).set_index("date")["price"]
    s = s.reindex(cal).ffill()
    s = s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
    return (s / s.iloc[0] * capital).rename(f"{sid} 報酬指數")


def bench_equal_weight(md, eligible: np.ndarray, rebalance_dates, start: str, end: str, capital: float) -> pd.Series:
    dates = md.dates
    t0, t1 = dates.searchsorted(pd.Timestamp(start)), dates.searchsorted(pd.Timestamp(end), "right") - 1
    reb = sorted({dates.searchsorted(pd.Timestamp(x)) for x in rebalance_dates
                  if pd.Timestamp(start) <= pd.Timestamp(x) <= pd.Timestamp(end)} | {t0})
    adj = md.adj_close                       # 已向前補值（停牌沿用最後收盤）
    val = np.full(t1 - t0 + 1, np.nan)
    v = capital
    for k, rs in enumerate(reb):
        re = reb[k + 1] if k + 1 < len(reb) else t1          # 下一次重新平衡日（含），最後一段到 t1
        js = np.flatnonzero(eligible[rs] & np.isfinite(adj[rs]))
        if len(js) == 0:
            val[rs - t0:re - t0 + 1] = v
            continue
        # rs 收盤等權買進，之後跟著還原價漂移（停牌／下市沿用最後價格），到 re 收盤再平衡
        rel = pd.DataFrame(adj[rs:re + 1, :][:, js] / adj[rs, js]).ffill().values
        path = v * np.nanmean(rel, axis=1)
        val[rs - t0:re - t0 + 1] = path
        v = path[-1]
    return pd.Series(val, index=dates[t0:t1 + 1], name="等權全股票池")
