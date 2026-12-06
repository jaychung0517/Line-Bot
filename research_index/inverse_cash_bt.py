"""大盤 B＋I＋底部「反向測試」：策略全現金（曝險 0）時改買 0050 反1（00632R），一有進場訊號就賣出。

規則：
  - 訊號用 index_strategy.compute（1999 起的加權指數完整歷史，與 LINE 推播同一份程式）。
  - T 日收盤曝險由 >0 變 0（B 出場）→ T+1 開盤買 00632R；T 日收盤曝險由 0 變 >0（B 買回）→ T+1 開盤賣出。
    這和原策略「T 日收盤判斷、下一個交易日開盤調整」同一個時點，所以反1 只是把原本閒置的現金換掉。
  - 回測期間：資料最後一天往前 10 年；起始日若已是全現金，起始日開盤買進。資料結束仍持有則以最後收盤計價。
  - 00632R 2024-12-11 恢復交易前 7 股併 1 股，之前的價格 ×7 還原。00632R 未配息。
  - 成本：手續費 0.1425%×2.8 折（買賣各一次）＋ ETF 證交稅 0.1%（賣出）；另列無成本。
  - 原策略全現金時報酬為 0（未計利息），因此「整體策略加上反1」的最終資產 = 原策略最終資產 × Π(1＋每筆報酬)。

用法：python -m research_index.inverse_cash_bt --raw RAW_DIR [--out 報告.md]
RAW_DIR 需有 FinMind 原始回應：TaiwanStockPrice_TAIEX.json、TaiwanStockPrice_00632R.json。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from index_strategy import compute

FEE = 0.001425 * 0.28
TAX = 0.001
REVERSE_SPLIT_DATE, REVERSE_SPLIT = "2024-12-11", 7.0


def load(raw: Path, sid: str) -> pd.DataFrame:
    d = pd.DataFrame(json.loads((raw / f"TaiwanStockPrice_{sid}.json").read_text())["data"])
    return d[d["close"] > 0].sort_values("date").reset_index(drop=True)


def inverse_prices(raw: Path) -> pd.DataFrame:
    r = load(raw, "00632R")[["date", "open", "close"]].copy()
    pre = r["date"] < REVERSE_SPLIT_DATE
    r.loc[pre, ["open", "close"]] *= REVERSE_SPLIT
    return r


def trades(st: pd.DataFrame, px: pd.DataFrame, start: str) -> pd.DataFrame:
    """st：compute() 結果（date、expo）；px：00632R 還原價。回傳逐筆交易。"""
    m = st[["date", "close", "expo"]].merge(px, on="date", how="inner", suffixes=("_idx", ""))
    m = m[m["date"] >= start].reset_index(drop=True)
    cash = (m["expo"] <= 1e-9).to_numpy()
    out, hold, ent = [], False, None
    if cash[0]:
        hold, ent = True, (0, "起始日已全現金")
    for i in range(len(m) - 1):
        if not hold and cash[i] and (i == 0 or not cash[i - 1]):
            hold, ent = True, (i + 1, m["date"][i])
        elif hold and not cash[i] and ent[0] <= i:
            out.append(_row(m, ent, i + 1, m["date"][i]))
            hold = False
    if hold:
        out.append(_row(m, ent, None, "資料結束（以收盤計價）"))
    return pd.DataFrame(out)


def _row(m, ent, xi, xsig):
    ei, esig = ent
    p0 = m["open"][ei]
    if xi is None:
        xi, p1, open_ = len(m) - 1, m["close"].iloc[-1], True
    else:
        p1, open_ = m["open"][xi], False
    seg = m.iloc[ei:xi + 1]
    gross = p1 / p0 - 1
    net = p1 * (1 - FEE - TAX) / (p0 * (1 + FEE)) - 1
    idx0, idx1 = m["close_idx"][max(ei - 1, 0)], m["close_idx"][xi - 1] if not open_ else m["close_idx"][xi]
    path = np.r_[p0, seg["close"].to_numpy()[:-1] if not open_ else seg["close"].to_numpy()] / p0
    return {"訊號日（出場現金）": esig, "買進日": m["date"][ei], "買進價": p0,
            "出場訊號日": xsig, "賣出日": m["date"][xi] + ("（未平倉）" if open_ else ""), "賣出價": p1,
            "交易日數": xi - ei, "毛報酬%": gross * 100, "淨報酬%": net * 100,
            "期間加權指數%": (idx1 / idx0 - 1) * 100,
            "持有中最差%": (path.min() - 1) * 100, "持有中最好%": (path.max() - 1) * 100}


def summary(tr: pd.DataFrame, col: str) -> dict:
    r = tr[col] / 100
    return {"筆數": len(r), "勝率%": (r > 0).mean() * 100, "平均%": r.mean() * 100, "中位數%": r.median() * 100,
            "最好%": r.max() * 100, "最差%": r.min() * 100, "累積%": (np.prod(1 + r) - 1) * 100}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--out")
    a = ap.parse_args()
    raw = Path(a.raw)
    tx = load(raw, "TAIEX")
    st = compute(tx["date"], tx["close"])
    px = inverse_prices(raw)
    end = st["date"].iloc[-1]
    start = (pd.Timestamp(end) - pd.DateOffset(years=a.years)).strftime("%Y-%m-%d")
    tr = trades(st, px, start)
    win = st[st["date"] >= start]
    cash_days = int((win["expo"] <= 1e-9).sum())
    held = int(tr["交易日數"].sum())
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(f"期間 {start}～{end}；交易日 {len(win)}，全現金 {cash_days} 天（{cash_days / len(win) * 100:.1f}%），持有反1 {held} 天")
    print(tr.round(2).to_string())
    for c in ("毛報酬%", "淨報酬%"):
        print(c, {k: round(v, 2) for k, v in summary(tr, c).items()})
    if a.out:
        Path(a.out).write_text(report(tr, start, end, len(win), cash_days, held), encoding="utf-8")


def report(tr, start, end, ndays, cash_days, held) -> str:
    sg, sn = summary(tr, "毛報酬%"), summary(tr, "淨報酬%")
    L = ["# 大盤 B＋I＋底部：全現金時改買 0050 反1（00632R）回測", "",
         f"- 期間：{start}～{end}（{ndays} 個交易日），訊號用 1999 起加權指數完整歷史計算（與 LINE 推播同一份程式）。",
         f"- 全現金天數：{cash_days} 天（{cash_days / ndays * 100:.1f}%）；實際持有反1：{held} 個交易日。",
         "- 規則：T 日收盤 B 出場（曝險變 0）→ T+1 開盤買 00632R；T 日收盤 B 買回 → T+1 開盤賣出。",
         "- 成本：手續費 0.1425%×2.8 折（買、賣各一次）＋證交稅 0.1%；00632R 2024-12 七股併一股已還原。",
         "- 原策略全現金時報酬當 0（沒算利息），所以整體策略加上反1後的最終資產 = 原策略 × (1＋反1 累積報酬)。", "",
         "## 總結", "", "| 項目 | 無成本 | 含成本 |", "|---|---:|---:|"]
    for k in sg:
        f = "{:.0f}" if k == "筆數" else "{:.2f}"
        L.append(f"| {k} | {f.format(sg[k])} | {f.format(sn[k])} |")
    L += ["", "## 逐筆", "", "| " + " | ".join(tr.columns) + " |", "|" + "---|" * len(tr.columns)]
    for _, r in tr.iterrows():
        L.append("| " + " | ".join(f"{v:.2f}" if isinstance(v, float) else str(v) for v in r) + " |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
