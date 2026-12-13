"""台股大盤研究第五輪：融資加碼正 2（M1 底部融資、M1 同訊號不融資、M2 B＋I 用融資）。

用法：python -m research_index.study5 --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_index.margin import simulate_margin
from research_index.study import START, _md, prepare, run_one
from research_index.study3 import walk_forward
from research_index.strategies import buy_hold, switch, trend_filter
from research_index.strategies3 import lever_episodes
from research_index.strategies4 import b_lever_vol
from research_index.strategies5 import KIND_TXT, KINDS, m1_plan, m1_switch, m2_plan, m3_plan, m3_switch

POL = {"liquidate": "斷頭", "topup": "補繳"}
WINDOWS = [("全期", "2000"), ("2006後", "2006"), ("2015後", "2015"), ("2023後", "2023")]


def run_margin(full, mask, plan, trade, policy):
    m = mask.to_numpy()
    sub = full[mask].reset_index(drop=True)
    return simulate_margin(sub, plan[m].reset_index(drop=True), np.asarray(trade)[m], policy=policy)


def all_runs(full, mask):
    f = full[["date", "taiex_close"]]
    runs = [("對照", "永遠抱 0050", run_one(full, mask, *buy_hold(f, "50"), {"w_50": 1.0})),
            ("對照", "B 趨勢濾網（EMA60、緩衝2%）", run_one(full, mask, *trend_filter(f, 0.0, 60, 0.02), {"w_50": 1.0})),
            ("對照", "I 波動加碼（目標20%、上限1.5倍、不融資）", run_one(full, mask, *b_lever_vol(f, 20, 1.5), {"w_50": 1.0})),
            ("對照", "第一輪切換法（20日跌≥5%→50%正2、站回EMA20）",
             run_one(full, mask, *switch(f, ("ret20", -5), 0.5, "ema20"), {"w_50": 1.0}))]
    for pol, (k, x), y in itertools.product(("liquidate", "topup"), KINDS, (0.25, 0.5, 1.0)):
        runs.append((f"M1 底部融資（{POL[pol]}）", f"{KIND_TXT[k].format(x)}｜融資{int(y * 100)}%",
                     run_margin(full, mask, *m1_plan(f, k, x, y), pol)))
    for (k, x), y in itertools.product(KINDS, (0.25, 0.5)):
        runs.append(("M1 同訊號不融資", f"{KIND_TXT[k].format(x)}｜曝險{1 + 1.6 * y:g}倍",
                     run_one(full, mask, *m1_switch(f, k, x, y), {"w_50": 1.0})))
    for (k, x), y in itertools.product(KINDS, (0.25, 0.5, 1.0)):
        runs.append(("M3 B＋底部融資（斷頭）", f"{KIND_TXT[k].format(x)}｜融資{int(y * 100)}%",
                     run_margin(full, mask, *m3_plan(f, k, x, y), "liquidate")))
    for (k, x), y in itertools.product(KINDS, (0.25, 0.5)):
        runs.append(("M3 B＋底部同訊號不融資", f"{KIND_TXT[k].format(x)}｜曝險{1 + 1.6 * y:g}倍",
                     run_one(full, mask, *m3_switch(f, k, x, y), {"w_50": 1.0})))
    for pol, tgt, cap in itertools.product(("liquidate", "topup"), (20, 25), (1.5, 2.0, 2.6)):
        runs.append((f"M2 B＋I 用融資（{POL[pol]}）", f"目標{tgt}%｜上限{cap:g}倍",
                     run_margin(full, mask, *m2_plan(f, tgt, cap), pol)))
    return runs


def describe(c):
    out = {}
    for lab, y in WINDOWS:
        m = metrics(c[c["date"] >= y].reset_index(drop=True))
        out[f"{lab}年化"], out[f"{lab}回落"] = m["cagr"], m["max_dd"]
    m = metrics(c)
    out["最差年"] = m["worst_year"]
    ep = lever_episodes(c)
    out["加碼段數"] = int(len(ep))
    out["失敗率%"] = float((ep["ret"] < 0).mean() * 100) if len(ep) else np.nan
    out["失敗平均%"] = float(ep.loc[ep["ret"] < 0, "ret"].mean() * 100) if len(ep) else np.nan
    out["成功平均%"] = float(ep.loc[ep["ret"] >= 0, "ret"].mean() * 100) if len(ep) else np.nan
    out["最差一段%"] = float(ep["ret"].min() * 100) if len(ep) else np.nan
    out["加碼時間%"] = float((c["w_l2"] > 1e-9).mean() * 100)
    out["追繳"] = int(c.attrs.get("calls", 0))
    out["斷頭"] = int(c.attrs.get("liquidations", 0))
    out["每年利息%"] = float(c["interest"].sum() / (len(c) / 252) * 100) if "interest" in c else 0.0
    return out


def report(series):
    full, mask = prepare(series)
    runs = all_runs(full, mask)
    rows = [{"族": fam, "做法": name, **describe(c)} for fam, name, c in runs]
    allm = pd.DataFrame(rows)
    curves = {f"{fam}｜{name}": c for fam, name, c in runs}
    fam_of = {f"{fam}｜{name}": fam for fam, name, _ in runs}
    L = ["# 台股大盤研究第五輪｜融資加碼正 2（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組。融資：自備 4 成、年利率 6.5%、維持率 <130% 追繳，"
         "兩個交易日後仍不足即處分（斷頭版不補錢、補繳版賣 0050 還款）。報酬皆為複利。正 2 在 2014 年前為模擬，並假設可融資。", "",
         "## 1. 各做法族逐年滾動（2006–2026，主要依據）", "",
         "每年只用過去 ≥5 年資料，在族內挑「年化÷回落」最高的參數，套用到下一年。", "",
         "| 做法族 | 年化% | 最大回落% | 2015後年化% | 2015後回落% | 2023後年化% | 最差年% |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k in [k for k in curves if fam_of[k] == "對照"]:
        d = describe(curves[k][curves[k]["date"] >= "2006"].reset_index(drop=True))
        L.append(f"| {k.split('｜', 1)[1]}（同期） | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | "
                 f"{d['2015後回落']:.2f} | {d['2023後年化']:.2f} | {d['最差年']:.2f} |")
    picks = []
    for fam in sorted({v for v in fam_of.values() if v != "對照"}):
        wf, ch = walk_forward({k: v for k, v in curves.items() if fam_of[k] == fam})
        d = describe(ch)
        L.append(f"| {fam}（逐年滾動） | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | "
                 f"{d['2015後回落']:.2f} | {d['2023後年化']:.2f} | {d['最差年']:.2f} |")
        picks.append((fam, wf))
    cols = ["族", "做法", "全期年化", "全期回落", "2006後年化", "2006後回落", "2015後年化", "2015後回落", "2023後年化",
            "最差年", "加碼段數", "失敗率%", "失敗平均%", "成功平均%", "最差一段%", "加碼時間%", "追繳", "斷頭", "每年利息%"]
    L += ["", "## 2. 全部組合（全期 2000–2026 會高估，僅參考）", "", _md(allm[cols]), "",
          "## 3. 逐年滾動每年選中的參數", ""]
    for fam, wf in picks:
        L += [f"### {fam}", "", _md(wf.assign(選中=wf["選中"].str.split("｜", n=1).str[1]), ".1f"), ""]
    L += ["## 4. 每一段融資加碼（各族最近一年選中的參數）", ""]
    for fam, wf in picks:
        if not (fam.startswith("M1 底部融資（斷頭") or fam.startswith("M3 B＋底部融資")):
            continue
        k = wf["選中"].iloc[-1]
        ep = lever_episodes(curves[k])
        ep["ret"] = (ep["ret"] * 100).round(2)
        L += [f"### {k}", "", _md(ep.rename(columns={"start": "開始", "end": "結束", "days": "天數", "ret": "組合報酬%"})), ""]
    L += ["## 5. 限制", "", "- 正 2 在 2014 年前為模擬；假設正 2 可融資、融資成數固定 6 成；未模擬融資期限。",
          "- 追繳處分以收盤價近似；實務為隔日開盤處分，急跌時可能更差。",
          "- 本輪做法看過前幾輪結果才設計，屬探索性；以第 1 節逐年滾動為準。", ""]
    return "\n".join(L), allm, curves


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(report(pd.read_parquet(a.series))[0], encoding="utf-8")


if __name__ == "__main__":
    main()
