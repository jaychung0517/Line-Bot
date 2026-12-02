"""台股大盤研究第三輪：事件觸發的波動＋趨勢（F）、市況階梯（G），正 2 與台指期兩種載具（規格 2026-12-02-index-round3-design）。

用法：python -m research_index.study3 --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_index.study import START, _md, prepare, run_one
from research_index.strategies import buy_hold, trend_filter, trend_lever, vol_target, vol_trend
from research_index.strategies3 import event_vol_trend, lever_episodes, regime_ladder

VEH = {"l2": "正2", "tx": "期貨"}


def configs(f):
    out = [("對照", "永遠抱 0050", *buy_hold(f, "50"), {"w_50": 1.0}),
           ("對照", "第二輪 B：EMA60 緩衝2% 之下現金", *trend_filter(f, 0.0, 60, 0.02), {"w_50": 1.0}),
           ("對照", "第二輪 E：EMA120 目標25% 每5日", *vol_trend(f, 120, 25), {"w_50": 1.0}),
           ("對照", "第二輪 C：EMA120 2倍 之下現金", *trend_lever(f, 120, 2.0, "cash"), {"w_50": 1.0})]
    for veh, ema, band, tgt, vk, th in itertools.product(("l2", "tx"), (60, 120, 200), (0.0, 0.02), (15, 20, 25),
                                                        ("20d", "60d", "ewma"), (0.1, 0.2, 0.3)):
        t, tr = event_vol_trend(f, ema, band, tgt, vk, th, vehicle=veh)
        out.append((f"F 事件波動＋趨勢（{VEH[veh]}）",
                    f"EMA{ema}｜緩衝{int(band * 100)}%｜目標{tgt}%｜{vk}｜門檻{int(th * 100)}%", t, tr, {"w_50": 1.0}))
    for veh, ema, band, (lo, hi), lev, below in itertools.product(("l2", "tx"), (60, 120, 200), (0.0, 0.02),
                                                                  ((12, 20), (15, 25), (18, 30)), (1.5, 2.0), (0.0, 0.5)):
        t, tr = regime_ladder(f, ema, band, lo, hi, lev, below, vehicle=veh)
        out.append((f"G 市況階梯（{VEH[veh]}）",
                    f"EMA{ema}｜緩衝{int(band * 100)}%｜波動{lo}/{hi}%｜最高{lev:g}倍｜之下{below:g}倍", t, tr,
                    {"w_50": 1.0}))
    return out


def _sub(c, a="2015-01-01"):
    return c[c["date"] >= a].reset_index(drop=True)


def describe(c: pd.DataFrame) -> dict:
    m, mp = metrics(c), metrics(_sub(c))
    ep = lever_episodes(c)
    yrs = len(c) / 252
    return {"cagr": m["cagr"], "max_dd": m["max_dd"], "calmar": m["calmar"], "worst_year": m["worst_year"],
            "longest_dd_days": m["longest_dd_days"], "post15_cagr": mp["cagr"], "post15_dd": mp["max_dd"],
            "trades_per_year": float((c["turnover"] > 0.02).sum() / yrs),
            "lever_eps": int(len(ep)), "lever_fail": float((ep["ret"] < 0).mean() * 100) if len(ep) else np.nan,
            "lever_avg": float(ep["ret"].mean() * 100) if len(ep) else np.nan}


def walk_forward(curves: dict, first_year=2006, min_years=5):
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
            score = m["cagr"] / max(abs(m["max_dd"]), 1.0)
            if np.isfinite(score) and score > best:
                best, best_k = score, k
        c = curves[best_k]
        prev = c[c["date"].str[:4] < y]["equity"].iloc[-1]
        cy = c[c["date"].str[:4] == y].copy()
        cy["r"] = cy["equity"].to_numpy() / np.r_[prev, cy["equity"].to_numpy()[:-1]] - 1
        parts.append(cy[["date", "r", "w_l2", "w_tx", "turnover"]])
        rows.append({"年": y, "選中": best_k, "當年%": (cy["equity"].iloc[-1] / prev - 1) * 100})
    ch = pd.concat(parts, ignore_index=True)
    ch["equity"] = np.cumprod(1 + ch["r"])
    return pd.DataFrame(rows), ch


COLS = {"name": "做法", "cagr": "年化%", "max_dd": "最大回落%", "calmar": "年化÷回落", "worst_year": "最差年%",
        "post15_cagr": "2015後年化%", "post15_dd": "2015後回落%", "trades_per_year": "每年調整次數",
        "lever_eps": "加槓桿段數", "lever_fail": "加槓桿失敗率%", "lever_avg": "每段平均%"}


def report(series: pd.DataFrame) -> str:
    full, mask = prepare(series)
    f = full[["date", "taiex_close"]]
    rows, curves, fam_of = [], {}, {}
    for fam, name, t, tr, init in configs(f):
        c = run_one(full, mask, t, tr, init)
        key = f"{fam}｜{name}"
        curves[key], fam_of[key] = c, fam
        rows.append({"族": fam, "name": name, **describe(c)})
    allm = pd.DataFrame(rows)
    keep = ["name", "cagr", "max_dd", "calmar", "worst_year", "post15_cagr", "post15_dd", "trades_per_year",
            "lever_eps", "lever_fail", "lever_avg"]
    L = ["# 台股大盤研究第三輪｜由市場條件決定何時調整（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組。T 日收盤判斷、T+1 收盤成交，已扣成本（含期貨期交稅、滑價、每月換倉）。"
         "正 2 在 2014 年前為模擬；「2015後」欄為正 2 實際價格期間。加槓桿失敗率＝曝險 >1 倍的每一段中，組合報酬為負的比例。", "",
         "## 1. 各做法族逐年滾動（主要依據）", "",
         "每年只用過去 ≥5 年的資料，在族內挑「年化÷回落」最高的參數，套用到下一年（2006–2026 串接）。", "",
         "| 做法族 | 年化% | 最大回落% | 年化÷回落 | 最差年% | 2015後年化% | 2015後回落% | 每年調整次數 | 加槓桿段數 | 加槓桿失敗率% |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    wf_all = []
    for fam in ["對照"] + sorted({v for v in fam_of.values() if v != "對照"}):
        if fam == "對照":
            for k in [k for k in curves if fam_of[k] == "對照"]:
                c = curves[k][curves[k]["date"] >= "2006"].reset_index(drop=True)
                d = describe(c)
                L.append(f"| {k.split('｜', 1)[1]}（同期） | {d['cagr']:.2f} | {d['max_dd']:.2f} | {d['calmar']:.2f} | "
                         f"{d['worst_year']:.2f} | {d['post15_cagr']:.2f} | {d['post15_dd']:.2f} | {d['trades_per_year']:.1f} | "
                         f"{d['lever_eps']} | {d['lever_fail']:.0f} |" if np.isfinite(d['lever_fail']) else
                         f"| {k.split('｜', 1)[1]}（同期） | {d['cagr']:.2f} | {d['max_dd']:.2f} | {d['calmar']:.2f} | "
                         f"{d['worst_year']:.2f} | {d['post15_cagr']:.2f} | {d['post15_dd']:.2f} | {d['trades_per_year']:.1f} | 0 | — |")
            continue
        wf, ch = walk_forward({k: v for k, v in curves.items() if fam_of[k] == fam})
        d = describe(ch)
        L.append(f"| {fam}（逐年滾動） | {d['cagr']:.2f} | {d['max_dd']:.2f} | {d['calmar']:.2f} | {d['worst_year']:.2f} | "
                 f"{d['post15_cagr']:.2f} | {d['post15_dd']:.2f} | {d['trades_per_year']:.1f} | {d['lever_eps']} | "
                 f"{d['lever_fail']:.0f} |")
        wf_all.append((fam, wf))
    L += ["", "## 2. 最大回落上限下的最佳組合（全期，會高估，僅參考）", "",
          "| 回落上限 | 做法族 | 做法 | 年化% | 最大回落% | 2015後年化% | 加槓桿失敗率% | 每年調整次數 |", "|---|---|---|---:|---:|---:|---:|---:|"]
    for cap in (20, 25, 30, 35, 40):
        ok = allm[allm["max_dd"] >= -cap]
        if len(ok):
            b = ok.sort_values("cagr", ascending=False).iloc[0]
            L.append(f"| ≤{cap}% | {b['族']} | {b['name']} | {b['cagr']:.2f} | {b['max_dd']:.2f} | {b['post15_cagr']:.2f} | "
                     f"{b['lever_fail']:.0f} | {b['trades_per_year']:.1f} |")
    L += ["", "## 3. 各做法族前 20 組（依年化÷回落）", ""]
    for fam in sorted(set(allm["族"])):
        d = allm[allm["族"] == fam].sort_values("calmar", ascending=False)[keep].rename(columns=COLS).head(20)
        L += [f"### {fam}", "", _md(d), ""]
    L += ["## 4. 逐年滾動每年選中的參數", ""]
    for fam, wf in wf_all:
        L += [f"### {fam}", "", _md(wf.assign(選中=wf["選中"].str.split("｜", n=1).str[1]), ".1f"), ""]
    L += ["## 5. 限制", "", "- 正 2 在 2014 年前為模擬；台指期未模擬保證金追繳；現金利率固定 1%。",
          "- F、G 是看過前兩輪後設計的，屬探索性；全期最佳一定高估，以第 1 節的逐年滾動為準。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(report(pd.read_parquet(a.series)), encoding="utf-8")


if __name__ == "__main__":
    main()
