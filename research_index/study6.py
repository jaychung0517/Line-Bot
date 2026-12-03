"""台股大盤研究第六輪：B＋I＋底部加碼合併；並比較「融資但保留現金」與不融資（部位相同）。

用法：python -m research_index.study6 --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import pandas as pd

from research_index.study import START, _md, prepare, run_one
from research_index.study3 import walk_forward
from research_index.study5 import describe, run_margin
from research_index.strategies import buy_hold, trend_filter
from research_index.strategies3 import lever_episodes
from research_index.strategies4 import b_lever_vol
from research_index.strategies5 import KIND_TXT, KINDS, m3_switch
from research_index.strategies6 import combined_margin_cash, combined_switch

LEVERS = (1.5, 1.8, 2.0)


def all_runs(full, mask):
    f = full[["date", "taiex_close"]]
    runs = [("對照", "永遠抱 0050", run_one(full, mask, *buy_hold(f, "50"), {"w_50": 1.0})),
            ("對照", "B 趨勢濾網", run_one(full, mask, *trend_filter(f, 0.0, 60, 0.02), {"w_50": 1.0})),
            ("對照", "B＋I（目標20%、上限1.5倍）", run_one(full, mask, *b_lever_vol(f, 20, 1.5), {"w_50": 1.0}))]
    for (k, x), y in itertools.product(KINDS, (0.25, 0.5)):
        runs.append(("B＋底部加碼（第五輪）", f"{KIND_TXT[k].format(x)}｜{1 + 1.6 * y:g}倍",
                     run_one(full, mask, *m3_switch(f, k, x, y), {"w_50": 1.0})))
    for (k, x), lev in itertools.product(KINDS, LEVERS):
        kw = dict(kind=k, x=x, bottom_lever=lev)
        name = f"{KIND_TXT[k].format(x)}｜底部{lev:g}倍"
        runs.append(("B＋I＋底部（不融資）", name, run_one(full, mask, *combined_switch(f, **kw), {"w_50": 1.0})))
        runs.append(("B＋I＋底部（融資保留現金）", name, run_margin(full, mask, *combined_margin_cash(f, **kw), "topup")))
    return runs


def report(series):
    full, mask = prepare(series)
    runs = all_runs(full, mask)
    allm = pd.DataFrame([{"族": fam, "做法": name, **describe(c)} for fam, name, c in runs])
    curves = {f"{fam}｜{name}": c for fam, name, c in runs}
    fam_of = {f"{fam}｜{name}": fam for fam, name, _ in runs}
    L = ["# 台股大盤研究第六輪｜B＋I＋底部加碼合併（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組。B 持有時曝險 ＝ max(I 波動加碼, 底部加碼期間的倍數)，"
         "B 出場全部出場。I 固定第四輪參數（目標波動 20%、上限 1.5 倍）。不融資版：0050 ＝ 2 − 曝險、正 2 ＝ 曝險 − 1；"
         "融資保留現金版：部位相同，正 2 自備 4 成、融資 6 成（年利率 6.5%），省下的本金放現金（年利率 1%），追繳先用現金補。報酬皆為複利。", "",
         "## 1. 各做法族逐年滾動（2006–2026，主要依據）", "",
         "| 做法族 | 年化% | 最大回落% | 2015後年化% | 2015後回落% | 2023後年化% | 最差年% |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k in [k for k in curves if fam_of[k] == "對照"]:
        d = describe(curves[k][curves[k]["date"] >= "2006"].reset_index(drop=True))
        L.append(f"| {k.split('｜', 1)[1]}（同期） | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | "
                 f"{d['2015後回落']:.2f} | {d['2023後年化']:.2f} | {d['最差年']:.2f} |")
    picks = []
    for fam in ["B＋底部加碼（第五輪）", "B＋I＋底部（不融資）", "B＋I＋底部（融資保留現金）"]:
        wf, ch = walk_forward({k: v for k, v in curves.items() if fam_of[k] == fam})
        d = describe(ch)
        L.append(f"| {fam}（逐年滾動） | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | "
                 f"{d['2015後回落']:.2f} | {d['2023後年化']:.2f} | {d['最差年']:.2f} |")
        picks.append((fam, wf))
    a = allm[allm["族"] == "B＋I＋底部（不融資）"].set_index("做法")
    m = allm[allm["族"] == "B＋I＋底部（融資保留現金）"].set_index("做法")
    diff = pd.DataFrame({"不融資 2006後年化": a["2006後年化"], "融資保留現金 2006後年化": m["2006後年化"],
                         "年化差": m["2006後年化"] - a["2006後年化"], "不融資 2006後回落": a["2006後回落"],
                         "融資保留現金 2006後回落": m["2006後回落"], "每年利息%": m["每年利息%"],
                         "追繳": m["追繳"], "斷頭": m["斷頭"]}).reset_index()
    cols = ["族", "做法", "全期年化", "全期回落", "2006後年化", "2006後回落", "2015後年化", "2015後回落", "2023後年化",
            "最差年", "加碼段數", "失敗率%", "失敗平均%", "成功平均%", "最差一段%", "加碼時間%", "追繳", "斷頭", "每年利息%"]
    L += ["", "## 2. 部位相同時：融資保留現金 vs 不融資", "", _md(diff), "",
          "## 3. 全部組合（全期會高估，僅參考）", "", _md(allm[cols]), "", "## 4. 逐年滾動每年選中的參數", ""]
    for fam, wf in picks:
        L += [f"### {fam}", "", _md(wf.assign(選中=wf["選中"].str.split("｜", n=1).str[1]), ".1f"), ""]
    k = picks[1][1]["選中"].iloc[-1]
    ep = lever_episodes(curves[k])
    ep["ret"] = (ep["ret"] * 100).round(2)
    L += [f"## 5. 每一段加碼（{k}）", "", _md(ep.rename(columns={"start": "開始", "end": "結束", "days": "天數",
                                                                "ret": "組合報酬%"})), "",
          "## 6. 限制", "", "- 正 2 在 2014 年前為模擬；融資版假設正 2 可融資、未模擬融資期限。",
          "- 合併做法是看過第四、五輪結果才設計的，屬探索性；以第 1 節逐年滾動為準。", ""]
    return "\n".join(L), allm, curves


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(report(pd.read_parquet(a.series))[0], encoding="utf-8")


if __name__ == "__main__":
    main()
