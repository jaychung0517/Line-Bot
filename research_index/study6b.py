"""台股大盤研究第六輪補充：融資「等值版」（0050 市值 ＝ 正 2 市值，曝險 2.14 倍）與「自備一半版」（曝險 3 倍），
對照不融資全部換正 2（2 倍）。三種底座：長抱 0050、B、B＋I。

用法：python -m research_index.study6b --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import pandas as pd

from research_index.study import START, _md, prepare, run_one
from research_index.study3 import walk_forward
from research_index.study5 import describe, run_margin
from research_index.strategies import buy_hold, trend_filter
from research_index.strategies4 import b_lever_vol
from research_index.strategies5 import KIND_TXT, KINDS, m1_plan, m1_switch, m3_plan, m3_switch
from research_index.strategies6 import combined_margin, combined_switch

EQ, HALF = 1 / 1.4, 1.25
VER = [("不融資全換正2（2倍）", None, None), ("融資等值（2.14倍，斷頭）", EQ, "liquidate"),
       ("融資等值（2.14倍，補繳）", EQ, "topup"), ("融資自備一半（3倍，斷頭）", HALF, "liquidate"),
       ("融資自備一半（3倍，補繳）", HALF, "topup")]


def all_runs(full, mask):
    f = full[["date", "taiex_close"]]
    runs = [("對照", "永遠抱 0050", run_one(full, mask, *buy_hold(f, "50"), {"w_50": 1.0})),
            ("對照", "B 趨勢濾網", run_one(full, mask, *trend_filter(f, 0.0, 60, 0.02), {"w_50": 1.0})),
            ("對照", "B＋I", run_one(full, mask, *b_lever_vol(f, 20, 1.5), {"w_50": 1.0}))]
    for (base, _), (ver, y, pol), (k, x) in itertools.product(
            [("長抱0050＋底部", 0), ("B＋底部", 1), ("B＋I＋底部", 2)], VER, KINDS):
        name = KIND_TXT[k].format(x)
        fam = f"{base}｜{ver}"
        if y is None:
            if base.startswith("長抱"):
                c = run_one(full, mask, *m1_switch(f, k, x, 0.625), {"w_50": 1.0})
            elif base == "B＋底部":
                c = run_one(full, mask, *m3_switch(f, k, x, 0.625), {"w_50": 1.0})
            else:
                c = run_one(full, mask, *combined_switch(f, kind=k, x=x, bottom_lever=2.0), {"w_50": 1.0})
        else:
            if base.startswith("長抱"):
                c = run_margin(full, mask, *m1_plan(f, k, x, y), pol)
            elif base == "B＋底部":
                c = run_margin(full, mask, *m3_plan(f, k, x, y), pol)
            else:
                c = run_margin(full, mask, *combined_margin(f, y, kind=k, x=x), pol)
        runs.append((fam, name, c))
    return runs


def report(series):
    full, mask = prepare(series)
    runs = all_runs(full, mask)
    allm = pd.DataFrame([{"族": fam, "做法": name, **describe(c)} for fam, name, c in runs])
    curves = {f"{fam}｜{name}": c for fam, name, c in runs}
    fam_of = {f"{fam}｜{name}": fam for fam, name, _ in runs}
    L = ["# 台股大盤研究第六輪補充｜融資等值版（0050 市值 ＝ 正 2 市值）（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組。底部期間："
         "不融資全換正 2（曝險 2 倍）；融資等值版：0050 與正 2 市值相同，正 2 自備 4 成（100 萬 → 0050 71.4 萬、正 2 71.4 萬、借 42.9 萬，曝險 2.14 倍）；"
         "融資自備一半版：50 萬留 0050、50 萬自備融資買正 2 125 萬（借 75 萬，曝險 3 倍）。融資年利率 6.5%、維持率 <130% 追繳。"
         "B＋I＋底部的融資版，I 的平時加碼也用融資補足。報酬皆為複利。", "",
         "## 1. 逐年滾動（2006–2026，每族在 6 種底部條件中逐年挑選）", "",
         "| 做法族 | 年化% | 最大回落% | 2015後年化% | 2015後回落% | 2023後年化% | 最差年% |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k in [k for k in curves if fam_of[k] == "對照"]:
        d = describe(curves[k][curves[k]["date"] >= "2006"].reset_index(drop=True))
        L.append(f"| {k.split('｜', 1)[1]}（同期） | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | "
                 f"{d['2015後回落']:.2f} | {d['2023後年化']:.2f} | {d['最差年']:.2f} |")
    for fam in dict.fromkeys(v for v in fam_of.values() if v != "對照"):
        _, ch = walk_forward({k: v for k, v in curves.items() if fam_of[k] == fam})
        d = describe(ch)
        L.append(f"| {fam} | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | {d['2015後回落']:.2f} | "
                 f"{d['2023後年化']:.2f} | {d['最差年']:.2f} |")
    sel = allm[allm["做法"].str.startswith("一年高點跌≥25%")]
    cols = ["族", "做法", "2006後年化", "2006後回落", "2015後年化", "2015後回落", "2023後年化", "最差年", "失敗平均%",
            "最差一段%", "追繳", "斷頭", "每年利息%"]
    L += ["", "## 2. 同一個底部條件（一年高點跌≥25%→站回EMA20）比較", "", _md(sel[cols]), "",
          "## 3. 全部組合", "", _md(allm[["族", "做法", "全期年化", "全期回落"] + cols[2:]]), "",
          "## 4. 限制", "", "- 正 2 在 2014 年前為模擬；假設正 2 可融資、融資成數固定 6 成；未模擬融資期限。",
          "- 追繳處分以收盤價近似；實務為隔日開盤處分，急跌時可能更差。", ""]
    return "\n".join(L), allm, curves


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(report(pd.read_parquet(a.series))[0], encoding="utf-8")


if __name__ == "__main__":
    main()
