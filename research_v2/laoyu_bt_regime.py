"""老余破底翻＋大盤多空濾網回測：只在大盤上漲階段才接訊號，看能不能改善。

大盤階段（都用加權指數收盤，訊號日當天收盤就知道，沒有未來函數；另用前一天狀態做嚴格檢查）：
  B      ＝大盤研究的 B 趨勢濾網：跌破 EMA60 超過 2% 轉空、站回 EMA60 以上 2% 轉多（research_index 候選策略的核心）
  E200   ＝收盤在 EMA200 之上（長期多頭）
  B+E200 ＝兩者都成立
三種定義都是照大盤研究既有的規則直接拿來用，沒有針對破底翻調參數。
讀 laoyu_bt 的輸出（signals／trades／ew_index）＋ V2 資料集裡的加權指數。
用法：python -m research_v2.laoyu_bt_regime --bt BT_OUT_DIR --data V2_ARTIFACT_DIR --out research_v2/reports/laoyu_bt_regime_YYYYMMDD.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from laoyu_shadow import LABEL
from research_v2.laoyu_bt_combo import SEEDS, combo, curve_stats, load, portfolio
from research_v2.laoyu_bt_report import PERIODS, _f, stats
from research_v2.mainline.events import load_taiex
from research_v2.shadow.laoyu_track import above_state as _above_state  # 與影子追蹤同一個定義

REGIMES = {"B": "大盤 B 多頭", "E200": "加權在 EMA200 上", "BE": "B 多頭＋EMA200 上"}


def market_regime(taiex: pd.DataFrame) -> pd.DataFrame:
    """每個交易日的大盤階段（當天收盤判斷）。"""
    c = taiex["close"].astype(float)
    e60 = c.ewm(span=60, adjust=False).mean().to_numpy()
    e200 = c.ewm(span=200, adjust=False).mean().to_numpy()
    b = _above_state(c.to_numpy(), e60, 0.02)
    e = c.to_numpy() > e200
    return pd.DataFrame({"date": taiex["date"].to_numpy(), "close": c.to_numpy(), "B": b, "E200": e, "BE": b & e})


def add_regime(t: pd.DataFrame, reg: pd.DataFrame, lag: int = 0) -> pd.DataFrame:
    r = reg.copy()
    for k in REGIMES:
        r[k] = r[k].shift(lag).fillna(False).astype(bool)
    return t.merge(r[["date"] + list(REGIMES)].rename(columns={"date": "signal_date"}), on="signal_date", how="left")


def _row(lab, name, g, v):
    s = stats(g[f"ret_{v}"])
    if not s["n"]:
        return f"| {lab} | {name} | 0 | — | — | — | — | — |"
    b = g[f"bench_{v}"].mean()
    return (f"| {lab} | {name} | {s['n']} | {_f(s['mean'])} | {s['win']:.0%} | {_f(s['pf'], 2, False)} | {_f(b)} | "
            f"{_f(s['mean'] - b)} |")


def filtered_curve(ret: pd.Series, on: pd.Series) -> pd.Series:
    """今天收盤判斷、明天開始持有（多頭持有，空頭現金）。"""
    return (1 + ret * on.shift(1).fillna(False).astype(float)).cumprod()


def build(bt: Path, data: Path) -> str:
    reg = market_regime(load_taiex(data))
    t = add_regime(load(bt), reg)
    t1 = add_regime(load(bt), reg, lag=1)
    ew = pd.read_parquet(bt / "ew_index.parquet")
    start = t["signal_date"].min()
    dates = [d for d in ew["date"] if d >= start]
    rs = reg.set_index("date").reindex(dates)
    e = ew.set_index("date")["close"].reindex(dates)
    ew_ret = e.pct_change().fillna(0.0)
    tx_ret = rs["close"].pct_change().fillna(0.0)
    L = ["# 老余破底翻＋大盤多空濾網回測", "",
         "> 問題：破底翻的獲利主要來自大盤上漲；如果只在大盤上漲階段才接訊號，效果會不會更好？",
         "> 大盤階段用加權指數收盤判斷，三種定義都直接沿用大盤研究既有規則，沒有為破底翻調參數："
         "**B 多頭**＝跌破 EMA60 超過 2% 轉空、站回 EMA60 以上 2% 轉多（大盤策略的核心）；"
         "**EMA200 上**＝收盤在 EMA200 之上；**B＋EMA200**＝兩者都成立。",
         "> 訊號、出場、成本與 `laoyu_bt_20261206.md` 相同（訊號日收盤進場、保守成本、到一比一賣一半）。"
         "「組合」＝52 週位階 ≥ 50%＋收在 EMA21 上，剩下一半用跌破擺動低點出場（`laoyu_bt_combo_20261206.md`）。",
         "> 只改**進場**：大盤不符合就不接；已進場的單不因大盤轉空提前出場。", ""]

    on = {k: rs[k].astype(bool) for k in REGIMES}
    L += ["## 一、大盤階段佔多少時間、多少訊號", "",
          "| 階段 | 佔交易日 | 標準破底翻訊號 | ICT破底翻訊號 |", "|---|---:|---:|---:|"]
    for k, name in REGIMES.items():
        L.append(f"| {name} | {on[k].mean():.0%} | {t.loc[t['pattern'] == 'std', k].mean():.0%} | "
                 f"{t.loc[t['pattern'] == 'ict', k].mean():.0%} |")

    L += ["", "## 二、每筆交易（保守成本）", "",
          "超額＝平均－同一段持有期間的等權全市場（含息）。**超額才是型態本身的選股能力**；平均報酬高但超額沒變，"
          "代表多賺的只是大盤。", ""]
    for k, lab in LABEL.items():
        p = t[t["pattern"] == k]
        L += [f"### {lab}", "", "| 版本 | 大盤 | 筆數 | 平均 | 勝率 | 獲利因子 | 同期全市場 | 超額 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
        for name, g, v in (("原規則（一比一全出）", p, "ALL1"), ("組合規則", p[combo(p)], "SWING")):
            L.append(_row(name, "不分", g, v))
            for rk, rn in REGIMES.items():
                L.append(_row(name, rn, g[g[rk]], v))
                L.append(_row(name, f"非{rn}", g[~g[rk]], v))
        L.append("")

    L += ["## 三、各期間與各年（組合規則＋B 多頭）", ""]
    for k, lab in LABEL.items():
        g = t[(t["pattern"] == k) & combo(t)]
        L += [f"### {lab}", "", "| 期間 | B 多頭筆數 | 平均 | 超額 | 非 B 多頭筆數 | 平均 | 超額 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
        rows = [(n, g[g["signal_date"].between(a, b)]) for n, a, b in PERIODS]
        rows += [(y, x) for y, x in g.groupby(g["signal_date"].str[:4])]
        for name, x in rows:
            cells = []
            for y in (x[x["B"]], x[~x["B"]]):
                s = stats(y["ret_SWING"])
                cells += [str(s["n"]), _f(s["mean"]), _f(s["mean"] - y["bench_SWING"].mean()) if s["n"] else "—"]
            L.append(f"| {name} | " + " | ".join(cells) + " |")
        L.append("")

    L += ["## 四、嚴格檢查：改用前一天的大盤狀態", "",
          "盤後 13:30 收盤時加權指數也差不多定了，所以主表用當天；這裡改用前一天收盤的狀態，確認結果不是靠當天資訊。", "",
          "| 型態 | 版本 | 大盤 | 當天狀態：筆數／平均／超額 | 前一天狀態：筆數／平均／超額 |", "|---|---|---|---|---|"]
    for k, lab in LABEL.items():
        for name, sel, v in (("原規則", lambda x: x, "ALL1"), ("組合規則", lambda x: x[combo(x)], "SWING")):
            for rk in ("B", "BE"):
                cells = []
                for tt in (t, t1):
                    g = sel(tt[tt["pattern"] == k])
                    g = g[g[rk]]
                    s = stats(g[f"ret_{v}"])
                    cells.append(f"{s['n']}／{_f(s['mean'])}／{_f(s['mean'] - g[f'bench_{v}'].mean())}")
                L.append(f"| {lab} | {name} | {REGIMES[rk]} | {cells[0]} | {cells[1]} |")

    L += ["", "## 五、資金模擬（最多同時 10 檔、每檔 10%；空頭不接訊號、放現金）", "",
          "| 型態 | 版本 | 年化報酬 | 最大回撤 | 符合的訊號 |", "|---|---|---:|---:|---:|"]
    for k, lab in [("std", LABEL["std"]), ("ict", LABEL["ict"]), ("both", "標準＋ICT合併")]:
        p = t[t["pattern"].isin(["std", "ict"])] if k == "both" else t[t["pattern"] == k]
        if k == "both":
            p = p.sort_values("pattern", ascending=False).drop_duplicates(["code", "signal_date"])
        c = p[combo(p)]
        for name, g, v in (("原規則", p, "ALL1"), ("原規則＋B 多頭", p[p["B"]], "ALL1"),
                           ("組合規則", c, "SWING"), ("組合規則＋B 多頭", c[c["B"]], "SWING"),
                           ("組合規則＋B＋EMA200", c[c["BE"]], "SWING")):
            res = [curve_stats(portfolio(g, v, sd, dates)) for sd in range(SEEDS)]
            L.append(f"| {lab} | {name} | {np.median([x[0] for x in res]):+.1f}% | "
                     f"{np.median([x[1] for x in res]):.1f}% | {len(g)} |")
    for name, cv in (("等權全市場（含息）長抱", (1 + ew_ret).cumprod()),
                     ("等權全市場＋B 濾網（多頭持有、空頭現金）", filtered_curve(ew_ret, on["B"])),
                     ("加權指數（不含息）長抱", (1 + tx_ret).cumprod()),
                     ("加權指數（不含息）＋B 濾網", filtered_curve(tx_ret, on["B"]))):
        cg, md = curve_stats(cv)
        L.append(f"| 對照 | {name} | {cg:+.1f}% | {md:.1f}% | — |")
    L += ["", "> 資金模擬只在出場日認列損益，持有中的浮動虧損沒算進去，實際回撤會更大；空位不夠時隨機挑，20 組亂數取中位數。",
          "> B 濾網對照組未扣交易成本。0050 含息同期年化約 +22.6%；大盤研究的 B（0050）2015 年後年化 16.9%、"
          "B＋I＋底部 24.8%（`research_index/reports/index_candidates_20261203.md`）。"]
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
