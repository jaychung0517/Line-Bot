"""美股大盤研究：共用的準備、回測與績效描述（第一、二輪共用）。"""
import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_us.engine import COST, simulate
from research_us.instruments import daily_returns
from research_us.series import build
from research_us.signals import ASSETS, Params, exposure, to_weights, to_weights_1x3x, trades

START = {"SPX": "1994-01-03", "NDX": "2000-01-03"}
PERIODS = [("2000–02", "2000", "2002"), ("2003–07", "2003", "2007"), ("2008–09", "2008", "2009"),
           ("2010–19", "2010", "2019"), ("2020–21", "2020", "2021"), ("2022", "2022", "2022"),
           ("2023起", "2023", "2099")]


def prepare(raw: dict, key: str, spread) -> pd.DataFrame:
    """全部列（含暖機）；ETF 上市前 r_* 為 NaN，由 run／hold 的起始日截掉。"""
    df = build(raw, key)
    return daily_returns(df, spread)


def run(rets: pd.DataFrame, p: Params, max_lever: int, start: str, mix: str = "ladder") -> pd.DataFrame:
    """mix："ladder"＝1 倍＋2 倍（＋3 倍），"1x3x"＝只用 1 倍＋3 倍（第三輪）。"""
    e, on = exposure(rets["close"].to_numpy(), p, detail=True)
    m = (rets["date"] >= start).to_numpy()
    sub = rets[m].reset_index(drop=True)
    e, on = e[m], on[m]
    w = to_weights(e, max_lever) if mix == "ladder" else to_weights_1x3x(e)
    init = {a: float(w[f"w_{a}"].iloc[0]) for a in ASSETS}
    c = simulate(sub, w, trades(e), ASSETS, initial=init)
    c["expo"], c["bottom_on"] = e, on
    return c


def hold(rets: pd.DataFrame, asset: str, start: str) -> pd.DataFrame:
    sub = rets[rets["date"] >= start].reset_index(drop=True)
    w = pd.DataFrame({f"w_{a}": float(a == asset) for a in ASSETS}, index=sub.index)
    return simulate(sub, w, np.zeros(len(sub), bool), ASSETS, initial={asset: 1.0})


def half_half(a: pd.DataFrame, b: pd.DataFrame, cost: float = COST) -> pd.DataFrame:
    """兩條曲線取日期交集，各半起始；每年第一個交易日收盤再平衡回 50:50（兩邊成交金額 × cost）。"""
    m = a[["date", "equity"]].merge(b[["date", "equity"]], on="date", suffixes=("_a", "_b"))
    ra = m["equity_a"].pct_change().fillna(0).to_numpy()
    rb = m["equity_b"].pct_change().fillna(0).to_numpy()
    yr = m["date"].str[:4].to_numpy()
    va = vb = 0.5
    eq = np.empty(len(m))
    for t in range(len(m)):
        if t > 0:
            va, vb = va * (1 + ra[t]), vb * (1 + rb[t])
            if yr[t] != yr[t - 1]:
                tot = va + vb
                tot -= abs(va - tot / 2) * 2 * cost
                va = vb = tot / 2
        eq[t] = va + vb
    return pd.DataFrame({"date": m["date"].to_numpy(), "equity": eq})


def period_cagr(curve: pd.DataFrame, y0: str, y1: str) -> float:
    d = curve["date"]
    if d.iloc[0][:4] > y0 or (d.iloc[0][:4] == y0 and d.iloc[0][5:] > "01-10"):
        return np.nan
    before = curve[d.str[:4] < y0]
    inside = curve[(d.str[:4] >= y0) & (d.str[:4] <= y1)]
    if inside.empty:
        return np.nan
    e0 = before["equity"].iloc[-1] if len(before) else inside["equity"].iloc[0]
    years = len(inside) / 252
    return ((inside["equity"].iloc[-1] / e0) ** (1 / years) - 1) * 100


def episodes(curve: pd.DataFrame) -> pd.DataFrame:
    """底部加碼各段：bottom_on 連續為 True 的區間（組合報酬從段前一日收盤算到段最後一日收盤）。"""
    on = curve["bottom_on"].to_numpy(bool)
    eq = curve["equity"].to_numpy()
    rows, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j + 1 < len(on) and on[j + 1]:
                j += 1
            e0 = eq[i - 1] if i else eq[i]
            rows.append({"開始": curve["date"].iloc[i], "結束": curve["date"].iloc[j], "天數": j - i + 1,
                         "組合報酬%": (eq[j] / e0 - 1) * 100})
            i = j + 1
        else:
            i += 1
    return pd.DataFrame(rows, columns=["開始", "結束", "天數", "組合報酬%"])


def describe(curve: pd.DataFrame) -> dict:
    m = metrics(curve)
    years = len(curve) / 252
    out = {"年化%": m["cagr"], "最大回落%": m["max_dd"], "最長套牢天數": m["longest_dd_days"],
           "最差年%": m["worst_year"], "年化÷回落": m["calmar"],
           "每年調整次數": float((curve["turnover"] > 0).sum() / years) if "turnover" in curve else np.nan}
    for name, y0, y1 in PERIODS:
        out[name] = period_cagr(curve, y0, y1)
    if "w_3x" in curve:
        out["3倍時間%"] = float((curve["w_3x"] > 1e-9).mean() * 100)
    return out
