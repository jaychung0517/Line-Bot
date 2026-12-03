"""台股大盤研究第四輪：以 B 為核心加槓桿（H 確認後加碼、I 波動加碼、J 動能加碼），正 2 與台指期。

用法：python -m research_index.study4 --series SERIES_PARQUET --out report.md
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_index.study import START, _md, prepare, run_one
from research_index.study3 import walk_forward
from research_index.strategies import buy_hold, trend_filter, trend_lever
from research_index.strategies3 import event_vol_trend, lever_episodes
from research_index.strategies4 import b_lever_confirm, b_lever_momentum, b_lever_vol

VEH = {"l2": "正2", "tx": "期貨"}
WINDOWS = [("全期", "2000"), ("2006後", "2006"), ("2015後", "2015"), ("2023後", "2023"), ("2024後", "2024")]


def configs(f):
    out = [("對照", "永遠抱 0050", *buy_hold(f, "50"), {"w_50": 1.0}),
           ("對照", "B 趨勢濾網（EMA60、緩衝2%）", *trend_filter(f, 0.0, 60, 0.02), {"w_50": 1.0}),
           ("對照", "E 波動＋趨勢（EMA120、目標25%、門檻20%）", *event_vol_trend(f, 120, 0.0, 25, "20d", 0.2), {"w_50": 1.0}),
           ("對照", "C 趨勢＋槓桿（EMA120、2倍）", *trend_lever(f, 120, 2.0, "cash"), {"w_50": 1.0})]
    for veh in ("l2", "tx"):
        for n, v, lev in itertools.product((10, 20), (18, 22), (1.5, 2.0)):
            out.append((f"H 確認後加碼（{VEH[veh]}）", f"站穩{n}天｜波動≤{v}%｜{lev:g}倍",
                        *b_lever_confirm(f, n, v, lev, veh), {"w_50": 1.0}))
        for tgt, cap in itertools.product((20, 25), (1.5, 2.0)):
            out.append((f"I 波動加碼（{VEH[veh]}）", f"目標{tgt}%｜上限{cap:g}倍", *b_lever_vol(f, tgt, cap, vehicle=veh),
                        {"w_50": 1.0}))
        for m, lev in itertools.product((5, 10), (1.5, 2.0)):
            out.append((f"J 動能加碼（{VEH[veh]}）", f"60日漲≥{m}%｜{lev:g}倍", *b_lever_momentum(f, m, lev, veh),
                        {"w_50": 1.0}))
    return out


def describe(c: pd.DataFrame, rolls: np.ndarray) -> dict:
    out = {}
    for lab, y in WINDOWS:
        s = c[c["date"] >= y].reset_index(drop=True)
        m = metrics(s)
        out[f"{lab}年化"], out[f"{lab}回落"] = m["cagr"], m["max_dd"]
    m = metrics(c)
    out["calmar"], out["worst_year"] = m["calmar"], m["worst_year"]
    ep = lever_episodes(c)
    yrs = len(c) / 252
    out["trades_per_year"] = float((c["turnover"] > 0.02).sum() / yrs)
    out["lever_time"] = float(((c["w_l2"] > 1e-9) | (c["w_tx"] > 1e-9)).mean() * 100)
    out["lever_eps"] = int(len(ep))
    out["lever_fail"] = float((ep["ret"] < 0).mean() * 100) if len(ep) else np.nan
    out["fail_avg"] = float(ep.loc[ep["ret"] < 0, "ret"].mean() * 100) if len(ep) else np.nan
    out["win_avg"] = float(ep.loc[ep["ret"] >= 0, "ret"].mean() * 100) if len(ep) else np.nan
    held_tx = np.r_[False, (c["w_tx"].to_numpy() > 1e-9)[:-1]]
    out["rolls_per_year"] = float((rolls & held_tx).sum() / yrs)
    return out


def report(series: pd.DataFrame) -> str:
    full, mask = prepare(series)
    f = full[["date", "taiex_close"]]
    rolls = full[mask]["tx_roll"].to_numpy(bool)
    rows, curves, fam_of = [], {}, {}
    for fam, name, t, tr, init in configs(f):
        c = run_one(full, mask, t, tr, init)
        key = f"{fam}｜{name}"
        curves[key], fam_of[key] = c, fam
        rows.append({"族": fam, "做法": name, **describe(c, rolls)})
    allm = pd.DataFrame(rows)
    b = allm[allm["做法"].str.startswith("B ")].iloc[0]
    allm["比B多賺(全期年化)"] = allm["全期年化"] - b["全期年化"]
    allm["比B多回落(全期)"] = allm["全期回落"] - b["全期回落"]
    allm["比B多賺(2015後)"] = allm["2015後年化"] - b["2015後年化"]
    allm["比B多回落(2015後)"] = allm["2015後回落"] - b["2015後回落"]
    L = ["# 台股大盤研究第四輪｜以 B 趨勢濾網為核心，何時加槓桿（2000–2026）", "",
         f"> 期間 {START}～{full['date'].iloc[-1]}，共 {len(allm)} 組。B＝加權指數跌破 EMA60 超過 2% 轉現金、站回 2% 買回 0050；"
         "各做法只在 B 持有時加槓桿。已扣成本，台指期含期交稅、滑價與每次換倉。正 2 在 2014 年前為模擬。", "",
         "## 1. 全部組合：和 B 比較（回落為負數，「多回落」為負表示回落更深）", "",
         _md(allm[["族", "做法", "全期年化", "全期回落", "比B多賺(全期年化)", "比B多回落(全期)", "2015後年化", "2015後回落",
                   "比B多賺(2015後)", "比B多回落(2015後)", "2023後年化", "2023後回落", "2024後年化", "2024後回落"]]), "",
         "## 2. 加槓桿的輸贏、交易與換倉", "",
         _md(allm[["族", "做法", "lever_time", "lever_eps", "lever_fail", "fail_avg", "win_avg", "trades_per_year",
                   "rolls_per_year", "worst_year", "calmar"]].rename(columns={
             "lever_time": "加槓桿時間%", "lever_eps": "加槓桿段數", "lever_fail": "失敗率%", "fail_avg": "失敗平均%",
             "win_avg": "成功平均%", "trades_per_year": "每年調整次數", "rolls_per_year": "每年換倉次數",
             "worst_year": "最差年%", "calmar": "年化÷回落"})), "",
         "## 3. 各做法族逐年滾動（2006–2026，主要依據）", "",
         "| 做法族 | 年化% | 最大回落% | 2015後年化% | 2015後回落% | 2023後年化% | 失敗率% | 每年調整次數 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    bb = curves[[k for k in curves if "B 趨勢濾網" in k][0]]
    for lab, c in [("B 趨勢濾網（同期）", bb[bb["date"] >= "2006"].reset_index(drop=True))] + [
            (fam + "（逐年滾動）", walk_forward({k: v for k, v in curves.items() if fam_of[k] == fam})[1])
            for fam in sorted({v for v in fam_of.values() if v != "對照"})]:
        d = describe(c, np.zeros(len(c), bool))
        L.append(f"| {lab} | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | {d['2015後回落']:.2f} | "
                 f"{d['2023後年化']:.2f} | {d['lever_fail']:.0f} | {d['trades_per_year']:.1f} |"
                 if np.isfinite(d["lever_fail"]) else
                 f"| {lab} | {d['全期年化']:.2f} | {d['全期回落']:.2f} | {d['2015後年化']:.2f} | {d['2015後回落']:.2f} | "
                 f"{d['2023後年化']:.2f} | — | {d['trades_per_year']:.1f} |")
    L += ["", "## 4. 限制", "", "- 正 2 在 2014 年前為模擬；台指期未模擬保證金追繳；現金利率固定 1%。",
          "- 本輪做法看過前三輪後設計，屬探索性；全期最佳會高估，以第 3 節逐年滾動為準。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(report(pd.read_parquet(a.series)), encoding="utf-8")


if __name__ == "__main__":
    main()
