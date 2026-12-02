"""台股大盤研究：跑全部做法、分段比較、切換法參數網格與逐年滾動選參數，輸出繁中報告。

用法：python -m research_index.study --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import Costs, metrics, simulate
from research_index.instruments import CASH, DIV_PRE2003, FEE_50, L2_DRAG, daily_returns
from research_index.strategies import (EXITS, FRACS, TRIGGERS, buy_hold, mix_monthly, switch, trend_filter,
                                       vol_target)

START = "2000-01-04"
PERIODS = [("2000–02", "2000", "2002"), ("2003–09", "2003", "2009"), ("2010–19", "2010", "2019"),
           ("2020–26", "2020", "2026")]
TRIG_TXT = {("ret20", -5): "20日跌≥5%", ("ret20", -7): "20日跌≥7%", ("ret20", -10): "20日跌≥10%",
            ("dev60", -5): "低於EMA60 5%", ("dev60", -8): "低於EMA60 8%"}
EXIT_TXT = {"ema20": "站回EMA20", "ema60": "站回EMA60", "dev60_p5": "乖離EMA60 +5%"}


def prepare(series: pd.DataFrame):
    r = daily_returns(series)
    full = r.copy()                              # 含 1999 暖機
    return full, full["date"] >= START


def run_one(full, mask, target, trade, initial):
    sub = full[mask].reset_index(drop=True)
    t = target[mask.to_numpy()].reset_index(drop=True)
    tr = np.asarray(trade)[mask.to_numpy()]
    return simulate(sub, t, pd.Series(tr), initial=initial, costs=Costs())


def strategies(full):
    f = full[["date", "taiex_close"]]
    out = {}
    out["1 永遠抱 0050"] = (*buy_hold(f, "50"), {"w_50": 1.0})
    out["2 永遠抱正 2"] = (*buy_hold(f, "l2"), {"w_l2": 1.0})
    out["3 切換法（20日跌≥5%、50%、站回EMA20）"] = (*switch(f, ("ret20", -5), 0.5, "ema20"), {"w_50": 1.0})
    out["4 固定 70% 0050＋30% 正 2"] = (*mix_monthly(f, 0.3), {"w_50": 0.7, "w_l2": 0.3})
    out["5a 趨勢濾網 EMA200（之下轉現金）"] = (*trend_filter(f, 0.0), {"w_50": 1.0})
    out["5b 趨勢濾網 EMA200（之下留 50%）"] = (*trend_filter(f, 0.5), {"w_50": 1.0})
    out["6a 波動目標 15%"] = (*vol_target(f, 15), {"w_50": 1.0})
    out["6b 波動目標 20%"] = (*vol_target(f, 20), {"w_50": 1.0})
    out["7 切換法期貨版（同第 3 種參數）"] = (*switch(f, ("ret20", -5), 0.5, "ema20", vehicle="tx"), {"w_50": 1.0})
    return out


def _row(name, curve):
    m = metrics(curve)
    lev = float(((curve["w_l2"] > 1e-9) | (curve["w_tx"] > 1e-9)).mean() * 100)
    return {"做法": name, "年化%": m["cagr"], "最大回落%": m["max_dd"], "最長套牢(交易日)": m["longest_dd_days"],
            "最差年%": m["worst_year"], "最差年": m["worst_year_label"], "年化÷回落": m["calmar"],
            "使用槓桿時間%": lev, "總報酬倍數": 1 + m["total"] / 100}


def period_table(curves: dict) -> pd.DataFrame:
    rows = []
    for name, c in curves.items():
        r = {"做法": name}
        for lab, a, b in PERIODS:
            sub = c[(c["date"].str[:4] >= a) & (c["date"].str[:4] <= b)]
            m = metrics(sub)
            r[f"{lab} 年化%"] = m["cagr"]
            r[f"{lab} 回落%"] = m["max_dd"]
        rows.append(r)
    return pd.DataFrame(rows)


def grid(full, mask, vehicle="l2"):
    f = full[["date", "taiex_close"]]
    rows, curves = [], {}
    for trig, frac, ex in itertools.product(TRIGGERS, FRACS, EXITS):
        t, tr = switch(f, trig, frac, ex, vehicle=vehicle)
        c = run_one(full, mask, t, tr, {"w_50": 1.0})
        key = (trig, frac, ex)
        curves[key] = c
        r = _row(f"{TRIG_TXT[trig]}｜{int(frac * 100)}%｜{EXIT_TXT[ex]}", c)
        r["key"] = key
        rows.append(r)
    return pd.DataFrame(rows), curves


def walk_forward(curves: dict, first_year=2006, min_years=5) -> pd.DataFrame:
    """每年 Y：用 2000～Y−1 的資料挑「年化÷回落」最高的參數，套用到 Y 年；串接各年樣本外報酬。"""
    rows = []
    years = sorted({d[:4] for d in next(iter(curves.values()))["date"]})
    for y in years:
        if int(y) < first_year:
            continue
        best, best_k = -np.inf, None
        for k, c in curves.items():
            past = c[c["date"].str[:4] < y]
            if past["date"].str[:4].nunique() < min_years:
                continue
            m = metrics(past)
            if np.isfinite(m["calmar"]) and m["calmar"] > best:
                best, best_k = m["calmar"], k
        c = curves[best_k]
        cy = c[c["date"].str[:4] == y]
        prev = c[c["date"].str[:4] < y]["equity"].iloc[-1]
        rows.append({"年": y, "選中參數": best_k, "當年報酬%": (cy["equity"].iloc[-1] / prev - 1) * 100})
    return pd.DataFrame(rows)


def _md(df: pd.DataFrame, fmt=".2f") -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(f"{v:{fmt}}" if isinstance(v, (float, np.floating)) else str(v) for v in r) + " |")
    return "\n".join(out)


def report(series: pd.DataFrame) -> str:
    full, mask = prepare(series)
    st = strategies(full)
    curves = {n: run_one(full, mask, t, tr, init) for n, (t, tr, init) in st.items()}
    main = pd.DataFrame([_row(n, c) for n, c in curves.items()])
    per = period_table(curves)
    g_l2, c_l2 = grid(full, mask, "l2")
    g_tx, c_tx = grid(full, mask, "tx")
    wf = walk_forward(c_l2)
    bh = curves["1 永遠抱 0050"].set_index("date")["equity"]
    wf_cum = float(np.prod(1 + wf["當年報酬%"] / 100))
    bh_years = bh[bh.index.str[:4] >= str(wf["年"].min())]
    bh_cum = float(bh_years.iloc[-1] / bh[bh.index.str[:4] < str(wf["年"].min())].iloc[-1])
    L = ["# 台股大盤研究｜0050、正 2、台指期 7 種做法回測（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}。T 日收盤判斷、T+1 日收盤成交。成本：手續費 0.1425%×2.8 折、ETF 證交稅 0.1%、"
         f"期貨每次調整 0.014%、每月換倉兩次。現金年利率 {CASH:.0%}（假設）。", "",
         "## 1. 資料與模擬", "",
         f"- 0050 上市（2003-06-30）前：報酬指數 − {FEE_50:.2%}／年；2003 前報酬指數 = 價格指數 + {DIV_PRE2003:.1%}／年股息（假設）。",
         f"- 正 2 上市（2014-10-31）前：2 × 報酬指數 − {L2_DRAG:.0%}／年（管理費＋資金成本）。2014–2026 重疊期年度誤差 RMSE 約 8.8 個百分點，"
         "上市前的正 2 數字只能看方向。",
         "- 台指期：近月連續序列實際報酬；保證金現金賺利率。", "",
         "## 2. 全期比較", "", _md(main), "",
         "## 3. 分段比較（年化%／最大回落%）", "", _md(per), "",
         "## 4. 切換法參數網格（正 2 版，全部列出）", "",
         "依「年化÷回落」排序；「永遠抱 0050」為基準。", "",
         _md(g_l2.drop(columns=["key"]).sort_values("年化÷回落", ascending=False)), "",
         "## 5. 切換法參數網格（台指期版）", "",
         _md(g_tx.drop(columns=["key"]).sort_values("年化÷回落", ascending=False).head(15)), "",
         "## 6. 逐年滾動選參數（正 2 版）", "",
         "每年只用之前的資料挑「年化÷回落」最高的參數，套用到當年；這才是事前就能做到的成績。", "",
         _md(wf.assign(選中參數=wf["選中參數"].map(lambda k: f"{TRIG_TXT[k[0]]}｜{int(k[1] * 100)}%｜{EXIT_TXT[k[2]]}")),
             ".1f"), "",
         f"- 滾動選參數 {wf['年'].min()}–{wf['年'].max()} 累積 **{wf_cum:.2f} 倍**；同期永遠抱 0050 **{bh_cum:.2f} 倍**。", "",
         "## 7. 已知限制", "",
         "- 正 2 上市前為模擬，誤差大；2000–2014 的正 2 與切換法數字只能看方向。",
         "- 2003 前的股息為假設值；現金利率為固定假設。",
         "- 未計入融資、稅務（股利所得）、追繳保證金等實務細節；期貨版假設保證金足夠且不會被追繳。",
         "- 參數網格共 45 組，看全期最好的一組會高估；以第 6 節的滾動結果為準。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    txt = report(pd.read_parquet(a.series))
    Path(a.out).write_text(txt, encoding="utf-8")
    print(txt[:6000])


if __name__ == "__main__":
    main()
