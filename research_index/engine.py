"""台股大盤研究：組合回測引擎與績效指標（規格 §4、§5）。

時點：target 與 trade 為 T 日收盤的決定；T+1 日收盤成交（扣成本）；新部位從 T+2 的日報酬開始生效。
部位：0050、正 2、現金為實際持有市值（三者合計＝權益）；台指期為名目曝險（w_tx × 權益），
      損益記入現金，名目隨期貨價格漂移；保證金放在現金中賺利率。
兩次交易之間各部位隨價格漂移，不自動再平衡。
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

ASSETS = ("50", "l2", "cash")


@dataclass(frozen=True)
class Costs:
    fee: float = 0.001425 * 0.28   # 買賣手續費
    etf_tax: float = 0.001         # ETF 賣出證交稅
    fut: float = 0.00014           # 期貨每次調整：期交稅 0.004% ＋ 滑價 0.01%


def simulate(returns: pd.DataFrame, target: pd.DataFrame, trade: pd.Series | None = None,
             initial: dict | None = None, costs: Costs = Costs()) -> pd.DataFrame:
    """returns：date, r_50, r_l2, r_tx, r_cash, tx_roll；target：w_50, w_l2, w_cash, w_tx（與 returns 同列序）。"""
    n = len(returns)
    trade = pd.Series(False, index=range(n)) if trade is None else pd.Series(trade).reset_index(drop=True)
    init = {"w_50": 0.0, "w_l2": 0.0, "w_cash": 1.0, "w_tx": 0.0}
    if initial:
        init = {"w_50": 0.0, "w_l2": 0.0, "w_cash": 0.0, "w_tx": 0.0, **initial}
    v = {a: init[f"w_{a}"] for a in ASSETS}
    notional = init["w_tx"]
    R = {a: returns[f"r_{a}"].to_numpy(float) for a in ("50", "l2", "cash", "tx")}
    roll = returns["tx_roll"].to_numpy(bool) if "tx_roll" in returns else np.zeros(n, bool)
    T = {k: target[k].to_numpy(float) for k in ("w_50", "w_l2", "w_cash", "w_tx")}
    tr = trade.to_numpy(bool)
    eq = np.empty(n); w50 = np.empty(n); wl2 = np.empty(n); wtx = np.empty(n); turn = np.zeros(n)
    for t in range(n):
        if t > 0:
            for a in ASSETS:
                v[a] *= 1 + R[a][t]
            v["cash"] += notional * R["tx"][t]
            notional *= 1 + R["tx"][t]
            if roll[t] and notional:
                v["cash"] -= abs(notional) * costs.fut * 2
        e = v["50"] + v["l2"] + v["cash"]
        if t > 0 and tr[t - 1]:                       # 前一日收盤的決定，今日收盤成交
            k = t - 1
            cost = 0.0
            for a in ("50", "l2"):
                d = T[f"w_{a}"][k] * e - v[a]
                cost += abs(d) * costs.fee + (max(-d, 0) * costs.etf_tax)
                turn[t] += abs(d) / e if e else 0
            new_notional = T["w_tx"][k] * e
            cost += abs(new_notional - notional) * costs.fut
            e -= cost
            for a in ("50", "l2"):
                v[a] = T[f"w_{a}"][k] * e
            v["cash"] = e - v["50"] - v["l2"]
            notional = T["w_tx"][k] * e
        eq[t] = e
        w50[t], wl2[t] = (v["50"] / e, v["l2"] / e) if e else (0, 0)
        wtx[t] = notional / e if e else 0
    return pd.DataFrame({"date": returns["date"].to_numpy(), "equity": eq, "w_50": w50, "w_l2": wl2,
                         "w_tx": wtx, "turnover": turn})


def metrics(curve: pd.DataFrame) -> dict:
    eq = curve["equity"].to_numpy(float)
    d = curve["date"].astype(str).to_numpy()
    years = len(eq) / 252
    peak = np.maximum.accumulate(eq)
    dd = eq / peak - 1
    longest = cur = 0
    for x in dd < 0:
        cur = cur + 1 if x else 0
        longest = max(longest, cur)
    yr = pd.Series(eq, index=pd.Index(d).str[:4]).groupby(level=0).agg(["first", "last"])
    prev_last = yr["last"].shift()
    yret = (yr["last"] / prev_last.fillna(yr["first"]) - 1) * 100
    cagr = (eq[-1] / eq[0]) ** (1 / years) - 1 if years > 0 else np.nan
    mdd = dd.min() * 100
    return {"cagr": cagr * 100, "max_dd": mdd, "longest_dd_days": int(longest), "worst_year": float(yret.min()),
            "worst_year_label": str(yret.idxmin()), "calmar": cagr * 100 / abs(mdd) if mdd < 0 else np.nan,
            "total": (eq[-1] / eq[0] - 1) * 100, "by_year": yret.round(2).to_dict()}
