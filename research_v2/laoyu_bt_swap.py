"""互換（藍圈壓力變支撐）十年回測報告：和標準破底翻、ICT破底翻同一套資料、出場與成本並列比較。

讀 laoyu_bt 的輸出（signals／trades／ew_index）＋ V2 資料集的加權指數（大盤 B 多空）。只含彙總數字，不含逐筆授權資料。
用法：python -m research_v2.laoyu_bt_swap --bt BT_OUT_DIR --data V2_ARTIFACT_DIR --out research_v2/reports/laoyu_bt_swap_YYYYMMDD.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import LABEL, PAUSE_TXT
from research_v2.laoyu_bt_combo import SEEDS, combo, curve_stats, portfolio
from research_v2.laoyu_bt_regime import add_regime, market_regime
from research_v2.laoyu_bt_report import PERIODS, _f, add_bench, closed_all, group_table, stats, variant_table
from research_v2.mainline.events import load_taiex
from research_v2.shadow.laoyu_track import VARIANT_TXT

META = ["code", "pattern", "signal_date", "pause_type", "pos52", "above_ema21", "rr", "has_surge", "fierce_break",
        "vol5", "blue_close_break", "yellow_vs_blue", "retrace", "retrace_band"]


def load_all(bt: Path, data: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sig = pd.read_parquet(bt / "signals.parquet")
    tr = pd.read_parquet(bt / "trades.parquet")
    ew = pd.read_parquet(bt / "ew_index.parquet")
    tr = tr.merge(sig[[c for c in META if c in sig]], on=["code", "pattern", "signal_date"], how="left")
    t = add_bench(closed_all(tr[tr["phase"].isin(["STOP", "TARGET", "MAX_HOLD"])]), ew)
    return sig, add_regime(t, market_regime(load_taiex(data))), tr


def _line(lab, name, g, v):
    s = stats(g[f"ret_{v}"])
    if not s["n"]:
        return f"| {lab} | {name} | 0 | — | — | — | — | — |"
    b = g[f"bench_{v}"].mean()
    return (f"| {lab} | {name} | {s['n']} | {_f(s['mean'])} | {s['win']:.0%} | {_f(s['pf'], 2, False)} | {_f(b)} | "
            f"{_f(s['mean'] - b)} |")


def build(bt: Path, data: Path) -> str:
    sig, t, tr = load_all(bt, data)
    ew = pd.read_parquet(bt / "ew_index.parquet")
    c = t[t["entry_mode"] == "close"]
    sw = sig[sig["pattern"] == "swap"]
    first, last = sig["signal_date"].min(), sig["signal_date"].max()
    years = (pd.Timestamp(last) - pd.Timestamp(first)).days / 365.25
    L = ["# 互換（藍圈壓力變支撐）十年回測", "",
         "> 規則：下紅圈為近 40 根新低（同 ICT）→ 右紅圈高於藍圈至少 1 ATR → 回檔最低價回到藍圈＋0.5 ATR 以內、"
         "收盤不跌破「藍圈−容忍」（容忍＝0.5 ATR 與 3% 取大，同兩點一線）→ 第一根停頓K進場。"
         "藍圈＝下紅圈前最近一個擺動高點（同 ICT 的藍圈）。不要求爆量。",
         "> 出場與成本同另外兩種：停損＝下紅圈；到一比一（右紅圈＋1R）先賣一半，停損移到成本；"
         "訊號日收盤進場、保守成本（全額手續費＋證交稅＋一檔滑價）。",
         f"> 資料：V2 研究資料集（官方還原價），普通股、訊號日前一天成交量 ≥ 200 張；訊號期間 {first}～{last}。", ""]

    L += ["## 一、訊號數量與重疊", "", "| 型態 | 訊號 | 股票數 | 每年平均 |", "|---|---:|---:|---:|"]
    for k, lab in LABEL.items():
        s = sig[sig["pattern"] == k]
        L.append(f"| {lab} | {len(s)} | {s['code'].nunique()} | {len(s) / years:.0f} |")
    keys = {k: set(zip(sig.loc[sig["pattern"] == k, "code"], sig.loc[sig["pattern"] == k, "signal_date"])) for k in LABEL}
    sk = keys["swap"]
    L += ["", f"互換訊號裡，同一天同一檔也是 ICT 訊號的 {len(sk & keys['ict']) / max(len(sk), 1):.0%}、"
          f"也是標準破底翻的 {len(sk & keys['std']) / max(len(sk), 1):.0%}；"
          f"互換獨有（另外兩種當天都沒有）{len(sk - keys['ict'] - keys['std']) / max(len(sk), 1):.0%}。"
          f"右紅圈期間曾收盤站上藍圈的 {sw['blue_close_break'].mean():.0%}。", ""]

    L += ["## 二、第一段結果（未達一比一前，訊號日收盤進場）", "",
          "| 型態 | 停損 | 達一比一 | 滿40日 | 持有中 |", "|---|---:|---:|---:|---:|"]
    for k, lab in LABEL.items():
        p = tr[(tr["pattern"] == k) & (tr["entry_mode"] == "close")]["phase"].value_counts(normalize=True)
        L.append(f"| {lab} | {p.get('STOP', 0):.0%} | {p.get('TARGET', 0):.0%} | {p.get('MAX_HOLD', 0):.0%} | "
                 f"{p.get('OPEN', 0) + p.get('PENDING', 0):.0%} |")
    L += ["", "> 互換的進場點在藍圈附近，通常比 ICT（回到 50% 以下）高，所以風險較大、報酬風險比較小。", ""]

    L += ["## 三、互換｜各種出場（訊號日收盤進場）", ""] + variant_table(c[c["pattern"] == "swap"])
    L += ["", "> 超額＝平均－同期等權全市場（含息）。「一比一全出」＝整筆在一比一出場；其他列＝一半在一比一出、另一半用該方式出。", ""]

    L += ["## 四、三種型態並列（一比一全出／組合規則／加大盤濾網）", "",
          "組合＝52 週位階 ≥ 50%＋收在 EMA21 上，剩下一半用跌破擺動低點出場；大盤 B 多頭＝加權跌破 EMA60 超過 2% 轉空、"
          "站回 2% 轉多。", "",
          "| 型態 | 版本 | 筆數 | 平均 | 勝率 | 獲利因子 | 同期全市場 | 超額 |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for k, lab in LABEL.items():
        p = c[c["pattern"] == k]
        cb = p[combo(p)]
        for name, g, v in (("原規則（一比一全出）", p, "ALL1"), ("原規則＋留一半擺動低點", p, "SWING"),
                           ("原規則＋大盤 B 多頭", p[p["B"]], "ALL1"), ("組合規則", cb, "SWING"),
                           ("組合規則＋大盤 B 多頭", cb[cb["B"]], "SWING")):
            L.append(_line(lab, name, g, v))
    L.append("")

    p = c[c["pattern"] == "swap"]
    L += ["## 五、互換｜穩定度（一比一全出／組合規則＋B 多頭）", "",
          "| 期間 | 筆數 | 一比一全出 | 超額 | 組合＋B 筆數 | 組合＋B 平均 | 超額 |", "|---|---:|---:|---:|---:|---:|---:|"]
    rows = [(n, p[p["signal_date"].between(a, b)]) for n, a, b in PERIODS]
    rows += [(y, x) for y, x in p.groupby(p["signal_date"].str[:4])]
    for name, x in rows:
        s = stats(x["ret_ALL1"])
        y = x[combo(x) & x["B"]]
        s2 = stats(y["ret_SWING"])
        L.append(f"| {name} | {s['n']} | {_f(s['mean'])} | {_f(s['mean'] - x['bench_ALL1'].mean()) if s['n'] else '—'} | "
                 f"{s2['n']} | {_f(s2['mean'])} | {_f(s2['mean'] - y['bench_SWING'].mean()) if s2['n'] else '—'} |")

    L += ["", "## 六、互換｜分組（一比一全出與留一半擺動低點）", "", "這些欄位只記錄不擋，看哪些值得之後變成條件。", ""]
    p = p.assign(pos_b=pd.cut(p["pos52"], [-0.01, 0.25, 0.5, 0.75, 1.01], labels=["0–25%", "25–50%", "50–75%", "75–100%"]),
                 rr_b=pd.cut(p["rr"], [0, 1.5, 2, 3, 5, np.inf], labels=["1–1.5", "1.5–2", "2–3", "3–5", "5+"]),
                 yv=pd.cut(p["yellow_vs_blue"], [-np.inf, -1, -0.5, 0, np.inf],
                           labels=["藍圈下 1ATR 以上", "藍圈下 0.5–1ATR", "藍圈下 0–0.5ATR", "沒碰到藍圈"]),
                 cmb=combo(p))
    V = ("ALL1", "SWING")
    L += group_table(p, "pause_type", "停頓K", lambda x: PAUSE_TXT.get(x, x), V) + [""]
    L += group_table(p, "yv", "黃圈最低點相對藍圈", variants=V) + [""]
    L += group_table(p, "blue_close_break", "曾收盤站上藍圈", lambda x: "是" if x else "否", V) + [""]
    L += group_table(p, "rr_b", "報酬風險比", variants=V) + [""]
    L += group_table(p, "pos_b", "52週位階", variants=V) + [""]
    L += group_table(p, "above_ema21", "收在EMA21上", lambda x: "是" if x else "否", V) + [""]
    L += group_table(p, "cmb", "組合條件", lambda x: "符合" if x else "不符合", V) + [""]
    L += group_table(p, "B", "大盤B", lambda x: "多頭" if x else "空頭", V) + [""]
    L += group_table(p, "has_surge", "爆量", lambda x: "有" if x else "無", V) + [""]

    start = c["signal_date"].min()
    dates = [d for d in ew["date"] if d >= start]
    L += ["## 七、資金模擬（最多同時 10 檔、每檔 10%）", "",
          "| 型態 | 版本 | 年化報酬 | 最大回撤 | 符合的訊號 |", "|---|---|---:|---:|---:|"]
    for k, lab in LABEL.items():
        q = c[c["pattern"] == k]
        cb = q[combo(q)]
        for name, g, v in (("原規則", q, "ALL1"), ("組合規則", cb, "SWING"), ("組合規則＋B 多頭", cb[cb["B"]], "SWING")):
            res = [curve_stats(portfolio(g, v, sd, dates)) for sd in range(SEEDS)]
            L.append(f"| {lab} | {name} | {np.median([x[0] for x in res]):+.1f}% | "
                     f"{np.median([x[1] for x in res]):.1f}% | {len(g)} |")
    e = ew.set_index("date")["close"].reindex(dates)
    cg, md = curve_stats(e / e.iloc[0])
    L += [f"| 對照 | 等權全市場（含息）長抱 | {cg:+.1f}% | {md:.1f}% | — |", "",
          "> 資金模擬只在出場日認列損益，持有中的浮動虧損沒算進去，實際回撤會更大；空位不夠時隨機挑，20 組亂數取中位數。"]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).write_text(build(Path(a.bt), Path(a.data)), encoding="utf-8")
    print(a.out)


if __name__ == "__main__":
    main()
