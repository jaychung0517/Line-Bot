"""老余破底翻十年回測報告：讀 laoyu_bt 的輸出，寫 Markdown 報告（只含彙總數字，不含逐筆授權資料）。

用法：python -m research_v2.laoyu_bt_report --bt BT_OUT_DIR --out research_v2/reports/laoyu_bt_YYYYMMDD.md
比較口徑：每種出場只用「所有出場都已結束」的同一批交易，避免各出場樣本不同。
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import LABEL, PAUSE_TXT
from research_v2.shadow.laoyu_track import PHASE_TXT, VARIANT_TXT, VARIANTS

PERIODS = [("2016–2019", "2016-01-01", "2019-12-31"), ("2020–2022", "2020-01-01", "2022-12-31"),
           ("2023–2026", "2023-01-01", "2026-12-31")]


def _f(x, d=2, pct=True):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    return f"{x:+.{d}f}%" if pct else f"{x:.{d}f}"


def stats(r: pd.Series) -> dict:
    r = pd.to_numeric(r, errors="coerce").dropna()
    if not len(r):
        return dict(n=0, mean=None, med=None, win=None, pf=None)
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    return dict(n=len(r), mean=r.mean(), med=r.median(), win=(r > 0).mean(), pf=gain / loss if loss > 0 else np.inf)


def closed_all(t: pd.DataFrame) -> pd.DataFrame:
    ok = np.ones(len(t), bool)
    for v in VARIANTS:
        ok &= (t[f"st_{v}"] == "CLOSED").to_numpy()
    return t[ok]


def add_bench(t: pd.DataFrame, ew: pd.DataFrame) -> pd.DataFrame:
    e = dict(zip(ew["date"], ew["close"]))
    t = t.copy()
    s = t["signal_date"].map(e)
    for v in VARIANTS:
        t[f"bench_{v}"] = (t[f"exit_{v}"].map(e) / s - 1) * 100
    return t


def variant_table(t: pd.DataFrame) -> list[str]:
    L = ["| 剩下一半的出場 | 筆數 | 平均（保守） | 平均（主成本） | 中位數 | 勝率 | 獲利因子 | 平均持有日 | 同期全市場 | 超額 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for v in VARIANTS:
        s = stats(t[f"ret_{v}"])
        if not s["n"]:
            continue
        b = t[f"bench_{v}"].mean()
        L.append(f"| {VARIANT_TXT[v]} | {s['n']} | {_f(s['mean'])} | {_f(t[f'retm_{v}'].mean())} | {_f(s['med'])} | "
                 f"{s['win']:.0%} | {_f(s['pf'], 2, False)} | {t[f'days_{v}'].mean():.1f} | {_f(b)} | {_f(s['mean'] - b)} |")
    return L


def group_table(t: pd.DataFrame, col: str, name: str, fmt=lambda x: x, variants=("ALL1", "EMA10")) -> list[str]:
    head = f"| {name} | 筆數 | " + " | ".join(f"{VARIANT_TXT[v]}平均 | 勝率" for v in variants) + " |"
    L = [head, "|---|---:|" + "---:|---:|" * len(variants)]
    for k, g in t.groupby(col, dropna=False, sort=True):
        cells = []
        for v in variants:
            s = stats(g[f"ret_{v}"])
            cells += [_f(s["mean"]), f"{s['win']:.0%}" if s["n"] else "—"]
        L.append(f"| {fmt(k)} | {len(g)} | " + " | ".join(cells) + " |")
    return L


def build(bt: Path) -> str:
    sig = pd.read_parquet(bt / "signals.parquet")
    tr = pd.read_parquet(bt / "trades.parquet")
    ew = pd.read_parquet(bt / "ew_index.parquet")
    meta = sig[["code", "pattern", "signal_date", "pause_type", "retrace_band", "has_surge", "pos52", "fierce_break",
                "vol5", "rr", "above_ema21"]]
    tr = tr.merge(meta, on=["code", "pattern", "signal_date"], how="left")
    first, last = sig["signal_date"].min(), sig["signal_date"].max()
    L = ["# 老余破底翻（標準／ICT／互換）十年回測", "",
         f"> 資料：V2 研究資料集（2016-01～2026-11，官方還原係數），普通股；訊號期間 {first}～{last}。",
         "> 規則：直接呼叫上線程式 `laoyu_shadow.detect_laoyu`（偵測）與 `laoyu_track.simulate`（出場），與影子追蹤完全相同。",
         "> 股票池：訊號日前一天成交量 ≥ 200 張（同主程式預篩）。報酬已扣成本；「保守」＝全額手續費＋證交稅＋一檔滑價，"
         "「主成本」＝手續費 2.8 折＋證交稅。", "> 出場：停損＝下紅圈；到一比一（右紅圈＋1R）先賣一半，隔天起停損移到進場價＋成本；"
         "剩下一半依各列方式出場（最長再 60 日）；未達標最長 40 日。", "",
         "## 一、訊號數量", "", "| 型態 | 訊號 | 股票數 | 每年平均 | 同日多個型態都符合 |", "|---|---:|---:|---:|---:|"]
    both = sig.groupby(["code", "signal_date"])["pattern"].nunique()
    n_both = int((both == 2).sum())
    years = (pd.Timestamp(last) - pd.Timestamp(first)).days / 365.25
    for k, lab in LABEL.items():
        s = sig[sig["pattern"] == k]
        L.append(f"| {lab} | {len(s)} | {s['code'].nunique()} | {len(s) / years:.0f} | {n_both} |")

    L += ["", "## 二、第一段結果（未達一比一前）", "",
          "| 型態 | 進場 | 停損 | 達一比一 | 滿40日 | 持有中（資料結束） | 未進場 |", "|---|---|---:|---:|---:|---:|---:|"]
    for k, lab in LABEL.items():
        for m, mt in (("close", "訊號日收盤"), ("open", "隔天開盤")):
            p = tr[(tr["pattern"] == k) & (tr["entry_mode"] == m)]["phase"].value_counts(normalize=True)
            L.append(f"| {lab} | {mt} | {p.get('STOP', 0):.0%} | {p.get('TARGET', 0):.0%} | {p.get('MAX_HOLD', 0):.0%} | "
                     f"{p.get('OPEN', 0) + p.get('PENDING', 0):.0%} | {p.get('NO_ENTRY', 0) + p.get('LIMIT_UP', 0):.0%} |")

    tr = add_bench(closed_all(tr[tr["phase"].isin(["STOP", "TARGET", "MAX_HOLD"])]), ew)
    for k, lab in LABEL.items():
        for m, mt in (("close", "訊號日收盤進場（主要）"), ("open", "隔天開盤進場（對照）")):
            t = tr[(tr["pattern"] == k) & (tr["entry_mode"] == m)]
            L += ["", f"## {lab}｜{mt}", ""] + variant_table(t)
    L += ["", "> 「一比一全出」是對照組：整筆在一比一出場。其他列＝一半在一比一出、另一半用該方式出。停損的單每列結果相同。",
          "> 同期全市場＝同一段持有期間的等權全市場（含息）報酬；超額＝平均－同期全市場。"]

    c = tr[tr["entry_mode"] == "close"]
    L += ["", "## 三、穩定度（訊號日收盤進場、保守成本）", ""]
    for k, lab in LABEL.items():
        t = c[c["pattern"] == k]
        L += [f"### {lab}", "", "| 期間 | 筆數 | " + " | ".join(VARIANT_TXT[v] for v in VARIANTS) + " |",
              "|---|---:|" + "---:|" * len(VARIANTS)]
        for name, a, b in PERIODS:
            g = t[t["signal_date"].between(a, b)]
            L.append(f"| {name} | {len(g)} | " + " | ".join(_f(g[f'ret_{v}'].mean()) for v in VARIANTS) + " |")
        L += ["", "| 年 | 筆數 | 一比一全出 | 勝率 | 同期全市場 |", "|---|---:|---:|---:|---:|"]
        for y, g in t.groupby(t["signal_date"].str[:4]):
            s = stats(g["ret_ALL1"])
            L.append(f"| {y} | {s['n']} | {_f(s['mean'])} | {s['win']:.0%} | {_f(g['bench_ALL1'].mean())} |")
        L.append("")

    L += ["## 四、分組（訊號日收盤進場、保守成本）", "",
          "這些欄位上線時「只記錄不擋」；這裡看哪些值得之後變成條件。", ""]
    c = c.assign(pos_b=pd.cut(c["pos52"], [-0.01, 0.25, 0.5, 0.75, 1.01], labels=["0–25%", "25–50%", "50–75%", "75–100%"]),
                 liq=np.where(c["vol5"] >= 1_000_000, "≥1000張", "<1000張"),
                 rr_b=pd.cut(c["rr"], [0, 1.5, 2, 3, 5, np.inf], labels=["1–1.5", "1.5–2", "2–3", "3–5", "5+"]))
    for k, lab in LABEL.items():
        t = c[c["pattern"] == k]
        L += [f"### {lab}", ""]
        L += group_table(t, "pause_type", "停頓K", lambda x: PAUSE_TXT.get(x, x)) + [""]
        if k == "ict":
            L += group_table(t, "retrace_band", "回檔深度") + [""]
        L += group_table(t, "rr_b", "報酬風險比") + [""]
        L += group_table(t, "pos_b", "52週位階") + [""]
        L += group_table(t, "has_surge", "爆量", lambda x: "有" if x else "無") + [""]
        L += group_table(t, "fierce_break", "破底很兇", lambda x: "是" if x else "否") + [""]
        L += group_table(t, "above_ema21", "收在EMA21上", lambda x: "是" if x else "否") + [""]
        L += group_table(t, "liq", "5日均量") + [""]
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
