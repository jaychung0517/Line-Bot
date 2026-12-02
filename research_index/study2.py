"""台股大盤研究第二輪：178 組做法 × 效率前緣 × 回落上限 × 各做法族逐年滾動（規格 2026-12-02-index-round2-design）。

用法：python -m research_index.study2 --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_index.study import PERIODS, START, _md, prepare, run_one
from research_index.strategies import (buy_hold, mix_monthly, switch, trend_filter, trend_lever, vol_target,
                                       vol_trend)

BELOW_TXT = {"0050": "之下 100% 0050", "half": "之下 50% 0050", "cash": "之下全現金"}


def configs(f):
    """回傳 [(族, 名稱, target, trade, initial)]。"""
    out = [("基準", "永遠抱 0050", *buy_hold(f, "50"), {"w_50": 1.0}),
           ("基準", "永遠抱正 2", *buy_hold(f, "l2"), {"w_l2": 1.0}),
           ("基準", "固定 70% 0050＋30% 正 2", *mix_monthly(f, 0.3), {"w_50": 0.7, "w_l2": 0.3})]
    for drop, ex, frac, prot in itertools.product((5, 10, 15, 20), (20, 60, 120, 200, 240), (0.3, 0.5, 1.0),
                                                  (0.10, 0.0)):
        t, tr = switch(f, ("ret20", -drop), frac, f"ema{ex}", protect=prot)
        out.append(("A 切換法", f"跌{drop}%｜站回EMA{ex}｜{int(frac * 100)}%｜{'保護' if prot else '無保護'}",
                    t, tr, {"w_50": 1.0}))
    for ema, below, band in itertools.product((60, 120, 200, 240), (0.0, 0.5), (0.0, 0.02)):
        t, tr = trend_filter(f, below, ema, band)
        out.append(("B 趨勢濾網", f"EMA{ema}｜之下留{int(below * 100)}%｜緩衝{int(band * 100)}%", t, tr, {"w_50": 1.0}))
    for ema, lever, below in itertools.product((60, 120, 200, 240), (1.5, 2.0), ("0050", "half", "cash")):
        t, tr = trend_lever(f, ema, lever, below)
        out.append(("C 趨勢＋槓桿", f"EMA{ema}｜之上{lever:g}倍｜{BELOW_TXT[below]}", t, tr, {"w_50": 1.0}))
    for target, every in itertools.product((15, 20, 25), (5, 20)):
        t, tr = vol_target(f, target, every)
        out.append(("D 波動調整", f"目標{target}%｜每{every}日", t, tr, {"w_50": 1.0}))
    for ema, target in itertools.product((120, 200, 240), (15, 20, 25)):
        t, tr = vol_trend(f, ema, target)
        out.append(("E 波動＋趨勢", f"EMA{ema}｜目標{target}%", t, tr, {"w_50": 1.0}))
    return out


def frontier(df: pd.DataFrame) -> pd.DataFrame:
    """依回落由小到大排序，只保留「年化高於所有回落更小者」的組合。"""
    d = df.reset_index(drop=True).assign(dd=df["max_dd"].abs().to_numpy()).sort_values(["dd", "cagr"],
                                                                                      ascending=[True, False])
    keep, best = [], -np.inf
    for i, r in d.iterrows():
        if r["cagr"] > best:
            keep.append(i)
            best = r["cagr"]
    return d.loc[keep].drop(columns="dd")


def walk_forward_chain(curves: dict, first_year=2006, min_years=5):
    """每年只用過去 ≥min_years 年挑「年化÷回落」最高者，串接當年日報酬，回傳 (逐年表, 串接權益)。"""
    years = sorted({d[:4] for d in next(iter(curves.values()))["date"]})
    rows, parts = [], []
    for y in years:
        if int(y) < first_year:
            continue
        best, best_k = -np.inf, None
        for k, c in curves.items():
            past = c[c["date"].str[:4] < y]
            if past["date"].str[:4].nunique() < min_years:
                continue
            m = metrics(past)
            score = m["cagr"] / max(abs(m["max_dd"]), 1.0)       # 回落至少以 1% 計，避免除以 0
            if np.isfinite(score) and score > best:
                best, best_k = score, k
        c = curves[best_k]
        prev = c[c["date"].str[:4] < y]["equity"].iloc[-1]
        cy = c[c["date"].str[:4] == y]
        parts.append(pd.DataFrame({"date": cy["date"], "r": cy["equity"].to_numpy() / np.r_[prev, cy["equity"].to_numpy()[:-1]] - 1}))
        rows.append({"年": y, "選中": best_k, "當年%": (cy["equity"].iloc[-1] / prev - 1) * 100})
    ch = pd.concat(parts, ignore_index=True)
    ch["equity"] = np.cumprod(1 + ch["r"])
    return pd.DataFrame(rows), ch[["date", "equity"]]


def report(series: pd.DataFrame) -> str:
    full, mask = prepare(series)
    f = full[["date", "taiex_close"]]
    rows, curves, fam_of = [], {}, {}
    for fam, name, t, tr, init in configs(f):
        c = run_one(full, mask, t, tr, init)
        curves[name], fam_of[name] = c, fam
        m = metrics(c)
        r = {"族": fam, "name": name, "cagr": m["cagr"], "max_dd": m["max_dd"], "calmar": m["calmar"],
             "worst_year": m["worst_year"], "longest_dd_days": m["longest_dd_days"]}
        for lab, a, b in PERIODS:
            mm = metrics(c[(c["date"].str[:4] >= a) & (c["date"].str[:4] <= b)])
            r[f"{lab}年化"] = mm["cagr"]
        rows.append(r)
    allm = pd.DataFrame(rows)
    bh = curves["永遠抱 0050"]
    show = lambda d: d.rename(columns={"name": "做法", "cagr": "年化%", "max_dd": "最大回落%", "calmar": "年化÷回落",
                                       "worst_year": "最差年%", "longest_dd_days": "最長套牢(日)"})
    L = ["# 台股大盤研究第二輪｜報酬與最大回落的平衡（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組（5 個做法族＋基準）。T 日收盤判斷、T+1 收盤成交，已扣成本。"
         "正 2 在 2014 年上市前為模擬，涉及正 2 的 2014 年前數字只能看方向。", "",
         "## 1. 效率前緣（同樣或更小的回落下，年化最高者）", "",
         _md(show(frontier(allm)[["族", "name", "cagr", "max_dd", "calmar", "worst_year", "longest_dd_days"]])), "",
         "## 2. 回落上限下的最佳組合（全期，會高估，僅供參考）", "",
         "| 最大回落上限 | 做法 | 年化% | 最大回落% | 最差年% |", "|---|---|---:|---:|---:|"]
    for cap in (25, 30, 35, 40, 50, 65):
        ok = allm[allm["max_dd"] >= -cap]
        if len(ok):
            b = ok.sort_values("cagr", ascending=False).iloc[0]
            L.append(f"| ≤{cap}% | {b['族']}｜{b['name']} | {b['cagr']:.2f} | {b['max_dd']:.2f} | {b['worst_year']:.2f} |")
    L += ["", "## 3. 各做法族逐年滾動（事前能做到的成績，主要依據）", "",
          "每年只用過去 ≥5 年的資料，在該族內挑「年化÷回落」最高的參數，套用到下一年；2006–2026 串接。", "",
          "| 做法族 | 年化% | 最大回落% | 年化÷回落 | 最差年% | 最常被選中的參數 |", "|---|---:|---:|---:|---:|---|"]
    wf_detail = []
    bh_w = bh[bh["date"] >= "2006"].reset_index(drop=True)
    mb = metrics(bh_w)
    L.append(f"| 永遠抱 0050（同期） | {mb['cagr']:.2f} | {mb['max_dd']:.2f} | {mb['calmar']:.2f} | {mb['worst_year']:.2f} | — |")
    for fam in ("A 切換法", "B 趨勢濾網", "C 趨勢＋槓桿", "D 波動調整", "E 波動＋趨勢"):
        cs = {k: v for k, v in curves.items() if fam_of[k] == fam}
        wf, ch = walk_forward_chain(cs)
        m = metrics(ch)
        top = wf["選中"].value_counts().index[0]
        L.append(f"| {fam} | {m['cagr']:.2f} | {m['max_dd']:.2f} | {m['calmar']:.2f} | {m['worst_year']:.2f} | {top} |")
        wf_detail.append((fam, wf))
    L += ["", "## 4. 各做法族全部組合（依年化÷回落排序）", ""]
    for fam in ("A 切換法", "B 趨勢濾網", "C 趨勢＋槓桿", "D 波動調整", "E 波動＋趨勢", "基準"):
        d = allm[allm["族"] == fam].sort_values("calmar", ascending=False).drop(columns="族")
        L += [f"### {fam}（{len(d)} 組）", "", _md(show(d).head(40 if fam.startswith("A") else 30)), ""]
    L += ["## 5. 逐年滾動每年選中的參數", ""]
    for fam, wf in wf_detail:
        L += [f"### {fam}", "", _md(wf, ".1f"), ""]
    L += ["## 6. 已知限制", "",
          "- 正 2 上市前為模擬；現金利率固定 1%；未計股利所得稅、融資與追繳。",
          "- C、E 族與緩衝變數是看過第一輪結果後加入，屬探索性；第 2 節的全期最佳一定高估，以第 3 節滾動結果為準。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    txt = report(pd.read_parquet(a.series))
    Path(a.out).write_text(txt, encoding="utf-8")
    print(txt[:5000])


if __name__ == "__main__":
    main()
