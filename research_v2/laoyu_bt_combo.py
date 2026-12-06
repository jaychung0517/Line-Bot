"""老余破底翻組合規則回測：52 週位階 ≥ 50%、收盤在 EMA21 之上、到一比一賣一半後剩下一半用「跌破擺動低點」出場。

讀 laoyu_bt 的輸出。兩個條件只看訊號日，所以「偵測時就加條件」＝「從原訊號裡挑出符合的」，結果完全相同。
另做簡單資金模擬：最多同時 10 檔、每檔用當時資金的 10%、出場日才認列損益（未計持有中的浮動損益，回撤會低估）；
同一天訊號多於空位時隨機挑（20 組亂數取中位數）。
用法：python -m research_v2.laoyu_bt_combo --bt BT_OUT_DIR --out research_v2/reports/laoyu_bt_combo_YYYYMMDD.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import LABEL
from research_v2.laoyu_bt_report import PERIODS, _f, add_bench, closed_all, stats

SLOTS, SEEDS = 10, 20


def load(bt: Path) -> pd.DataFrame:
    s = pd.read_parquet(bt / "signals.parquet")
    t = pd.read_parquet(bt / "trades.parquet")
    t = t.merge(s[["code", "pattern", "signal_date", "pos52", "above_ema21"]], on=["code", "pattern", "signal_date"])
    t = t[t["phase"].isin(["STOP", "TARGET", "MAX_HOLD"]) & (t["entry_mode"] == "close")]
    return add_bench(closed_all(t), pd.read_parquet(bt / "ew_index.parquet"))


def combo(t: pd.DataFrame) -> pd.Series:
    return (t["pos52"] >= 0.5) & t["above_ema21"].astype(bool)


def portfolio(t: pd.DataFrame, v: str, seed: int, dates: list) -> pd.Series:
    """回傳每個交易日的資金（出場日認列）。"""
    rng = np.random.default_rng(seed)
    t = t.assign(_r=rng.random(len(t))).sort_values(["signal_date", "_r"])
    by_day = {d: g for d, g in t.groupby("signal_date")}
    eq, open_pos, curve = 1.0, [], {}
    for d in dates:
        still = []
        for exit_d, amt, ret in open_pos:
            if exit_d <= d:
                eq += amt * ret / 100
            else:
                still.append((exit_d, amt, ret))
        open_pos = still
        for _, r in by_day.get(d, pd.DataFrame()).iterrows():
            if len(open_pos) >= SLOTS:
                break
            open_pos.append((r[f"exit_{v}"], eq / SLOTS, r[f"ret_{v}"]))
        curve[d] = eq + 0.0
    return pd.Series(curve)


def curve_stats(c: pd.Series) -> tuple:
    years = (pd.Timestamp(c.index[-1]) - pd.Timestamp(c.index[0])).days / 365.25
    cagr = c.iloc[-1] ** (1 / years) - 1
    mdd = (c / c.cummax() - 1).min()
    return cagr * 100, mdd * 100


def build(bt: Path) -> str:
    t = load(bt)
    ew = pd.read_parquet(bt / "ew_index.parquet")
    start = t["signal_date"].min()
    dates = [d for d in ew["date"] if d >= start]
    e = ew.set_index("date")["close"]
    ew_c = e.loc[dates] / e.loc[dates[0]]
    L = ["# 老余破底翻組合規則回測", "",
         "> 組合規則＝原規則＋**52 週位階 ≥ 50%**＋**收盤在 EMA21 之上**；到一比一賣一半、停損移到成本，"
         "剩下一半**跌破擺動低點**出場。訊號日收盤進場，保守成本（全額手續費＋證交稅＋一檔滑價）。",
         "> 資料與出場規則同 `laoyu_bt_20261206.md`（2016-07～2026-11，官方還原價）。",
         "> **重要：這組條件是看過同一段十年資料後挑出來的，下面的數字一定比未來真實表現樂觀。**", ""]

    L += ["## 一、每筆交易", "",
          "| 型態 | 版本 | 筆數 | 每年 | 平均 | 中位數 | 勝率 | 獲利因子 | 最差一筆 | 同期全市場 | 超額 |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    yrs = (pd.Timestamp(t["signal_date"].max()) - pd.Timestamp(start)).days / 365.25
    for k, lab in LABEL.items():
        p = t[t["pattern"] == k]
        for name, g, v in (("原規則＋一比一全出", p, "ALL1"), ("原規則＋留一半擺動低點", p, "SWING"),
                           ("組合條件＋一比一全出", p[combo(p)], "ALL1"), ("**組合規則**", p[combo(p)], "SWING")):
            s = stats(g[f"ret_{v}"])
            b = g[f"bench_{v}"].mean()
            L.append(f"| {lab} | {name} | {s['n']} | {s['n'] / yrs:.0f} | {_f(s['mean'])} | {_f(s['med'])} | "
                     f"{s['win']:.0%} | {_f(s['pf'], 2, False)} | {_f(g[f'ret_{v}'].min(), 1)} | {_f(b)} | {_f(s['mean'] - b)} |")

    L += ["", "## 二、各期間與各年（組合規則）", ""]
    for k, lab in LABEL.items():
        g = t[(t["pattern"] == k) & combo(t)]
        L += [f"### {lab}", "", "| 期間 | 筆數 | 平均 | 勝率 | 同期全市場 | 超額 |", "|---|---:|---:|---:|---:|---:|"]
        for name, a, b in PERIODS:
            x = g[g["signal_date"].between(a, b)]
            s = stats(x["ret_SWING"])
            L.append(f"| {name} | {s['n']} | {_f(s['mean'])} | {s['win']:.0%} | {_f(x['bench_SWING'].mean())} | "
                     f"{_f(s['mean'] - x['bench_SWING'].mean())} |")
        L += ["", "| 年 | 筆數 | 平均 | 勝率 | 同期全市場 | 超額 |", "|---|---:|---:|---:|---:|---:|"]
        for y, x in g.groupby(g["signal_date"].str[:4]):
            s = stats(x["ret_SWING"])
            L.append(f"| {y} | {s['n']} | {_f(s['mean'])} | {s['win']:.0%} | {_f(x['bench_SWING'].mean())} | "
                     f"{_f(s['mean'] - x['bench_SWING'].mean())} |")
        r = g.sort_values("signal_date")["ret_SWING"].to_numpy() <= 0
        streak = max((len(x) for x in "".join("1" if v else "0" for v in r).split("0")), default=0)
        L += ["", f"按訊號日排序，最長連續虧損 {streak} 筆。", ""]

    L += ["## 三、資金模擬（最多同時 10 檔、每檔 10%）", "",
          "| 型態 | 版本 | 年化報酬 | 最大回撤 | 交易筆數（中位數） |", "|---|---|---:|---:|---:|"]
    cagr_m, mdd_m = curve_stats(ew_c)
    for k, lab in [("std", LABEL["std"]), ("ict", LABEL["ict"]), ("both", "標準＋ICT合併")]:
        p = t[t["pattern"].isin(["std", "ict"])] if k == "both" else t[t["pattern"] == k]
        if k == "both":
            p = p.sort_values("pattern", ascending=False).drop_duplicates(["code", "signal_date"])   # 同日兩型態算一筆
        for name, g, v in (("原規則＋一比一全出", p, "ALL1"), ("**組合規則**", p[combo(p)], "SWING")):
            res = [curve_stats(portfolio(g, v, sd, dates)) for sd in range(SEEDS)]
            L.append(f"| {lab} | {name} | {np.median([x[0] for x in res]):+.1f}% | {np.median([x[1] for x in res]):.1f}% | "
                     f"{len(g)} |")
    L += [f"| 對照 | 等權全市場（含息） | {cagr_m:+.1f}% | {mdd_m:.1f}% | — |", "",
          "> 資金模擬只在出場日認列損益，持有中的浮動虧損沒算進去，實際回撤會更大；空位不夠時隨機挑，20 組亂數取中位數。",
          "> 交易筆數是符合條件的訊號數；空位滿時會略過，實際成交筆數較少。"]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(build(Path(a.bt)), encoding="utf-8")
    print(a.out)


if __name__ == "__main__":
    main()
