"""美股大盤研究第一輪：台股 B＋I＋底部參數原封不動套用到美股（規格 §9 第一輪）。

用法：python -m research_us.study1 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.study import _md
from research_us.evaluate import PERIODS, START, describe, episodes, half_half, hold, prepare, run
from research_us.fetch import load_raw
from research_us.instruments import calibrate, rmse, sim_error
from research_us.series import build, qa
from research_us.signals import TW, Params

NAMES = {"SPX": "S&P 500", "NDX": "Nasdaq 100", "HALF": "S&P／Nasdaq 各半"}
ETF = {"SPX": ("SPY", "SSO", "UPRO"), "NDX": ("QQQ", "QLD", "TQQQ")}
# 台股第六輪（research_index/reports/index_r6_summary_20261203.md 第一節、第三節），2006–2026
TW_ROWS = [("永遠抱 0050", 14.4, -55.8), ("B 趨勢濾網", 12.4, -23.1), ("B＋I", 14.5, -26.1),
           ("B＋I＋底部（台股參數固定）", 20.0, -28.7)]
COLS = ["年化%", "最大回落%", "最長套牢天數", "最差年%", "年化÷回落", "每年調整次數"] + [p[0] for p in PERIODS]


def strategies(rets, start):
    return {"長抱 1 倍": hold(rets, "1x", start), "長抱 2 倍": hold(rets, "2x", start),
            "長抱 3 倍": hold(rets, "3x", start),
            "B": run(rets, Params(use_i=False, use_bottom=False), 2, start),
            "B＋I": run(rets, Params(use_bottom=False), 2, start),
            "B＋I＋底部": run(rets, TW, 2, start)}


def _table(curves: dict) -> pd.DataFrame:
    t = pd.DataFrame([{"做法": k, **{c: describe(v)[c] for c in COLS}} for k, v in curves.items()])
    return t.astype(object).where(t.notna(), "—")


def _since(c: pd.DataFrame, y: str) -> pd.DataFrame:
    return c[c["date"] >= y].reset_index(drop=True)


def compute(raw: dict):
    out = {"qa": {}, "spread": {}, "err": {}, "curves": {}}
    for k in ("SPX", "NDX"):
        df = build(raw, k)
        out["qa"][k] = qa(df)
        s = calibrate(df)
        out["spread"][k], out["err"][k] = s, sim_error(df, s)
        out["curves"][k] = strategies(prepare(raw, k, s), START[k])
    out["curves"]["HALF"] = {n: half_half(out["curves"]["SPX"][n], out["curves"]["NDX"][n])
                             for n in out["curves"]["SPX"]}
    return out


def report(res: dict, raw_last: str) -> str:
    L = ["# 美股大盤研究第一輪｜台股參數原封不動（2026-12-10）", "",
         f"> 資料至 {raw_last}。規則與 `index_strategy.py` 相同（測試保證曝險逐日一致）：B＝EMA60±2%；"
         "I＝EMA200 之上依 20 日波動把曝險拉到 20%÷波動（1～1.5 倍，差 ≥0.2 才調）；底部＝一年高點跌 ≥25% 後站回 EMA20 → 2 倍。"
         "曝險 E 介於 1～2：1 倍 ＝ 2−E、2 倍 ＝ E−1。T 日收盤判斷、T+1 收盤成交，每次買賣扣 0.05%；"
         "1 倍 ETF 股息扣 30% 預扣稅；現金 ＝ 國庫券利率 − 0.5%。報酬以美元計、皆為複利。", "",
         "S&P 從 1994 起算（^GSPC 1990 起暖機）；Nasdaq 從 2000 起算（QQQ 1999-03 起暖機，EMA200 暖機不足一年）；"
         "各半＝兩者同名做法各半、每年初再平衡（2000 起）。", ""]
    L += ["## 1. 三個市場的結果", ""]
    for k in ("SPX", "NDX", "HALF"):
        L += [f"### {NAMES[k]}", "", _md(_table(res["curves"][k])), ""]
    L += ["## 2. 與台股並排（2006–2026 同期）", "",
          "| 做法 | 台股 年化% | 台股 回落% | S&P 年化% | S&P 回落% | Nasdaq 年化% | Nasdaq 回落% | 各半 年化% | 各半 回落% |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    us = ("長抱 1 倍", "B", "B＋I", "B＋I＋底部")
    for (tw_name, a, d), u in zip(TW_ROWS, us):
        cells = []
        for k in ("SPX", "NDX", "HALF"):
            x = describe(_since(res["curves"][k][u], "2006"))
            cells += [f"{x['年化%']:.1f}", f"{x['最大回落%']:.1f}"]
        L.append(f"| {tw_name}／{u} | {a:.1f} | {d:.1f} | " + " | ".join(cells) + " |")
    L += ["", "台股欄取自第六輪報告（台股 B＋I＋底部為事後最佳一組 20.0%；逐年滾動 18.9%、−33.1%）。", ""]
    L += ["## 3. 底部加碼每一段", ""]
    for k in ("SPX", "NDX"):
        ep = episodes(res["curves"][k]["B＋I＋底部"])
        L += [f"### {NAMES[k]}", "", _md(ep) if len(ep) else "（無）", ""]
    L += ["## 4. 資料與模擬檢查", ""]
    for k in ("SPX", "NDX"):
        q = res["qa"][k]
        e = res["err"][k]
        r = rmse(e)
        a, b, c = ETF[k]
        L += [f"### {NAMES[k]}", "",
              f"- 重複日期 {q['dup_dates']}、訊號缺值 {q['missing_sig']}、利率缺值 {q['rate_missing']}；"
              f"訊號{'改用 Adj_Close（偵測到疑似未還原分割）' if q['sig_uses_adj'] else '用收盤價（已還原分割）'}。",
              f"- 單日漲跌 ≥25% 的日子：{', '.join(f'{d} {col} {v:+.1f}%' for d, col, v in q['big_moves']) or '無'}"
              "（全是 2020-03 與 2025-04 的 3 倍 ETF，屬真實行情）。",
              f"- {a} 每年股息殖利率（%）：" + "、".join(f"{y} {v:.2f}" for y, v in q["div_yield_by_year"].items()),
              f"- 槓桿模擬利差（校正後）：2 倍 {res['spread'][k][2]}%、3 倍 {res['spread'][k][3]}%；"
              f"年度誤差方均根：{b} {r['2倍']:.2f}、{c} {r['3倍']:.2f} 個百分點（門檻 5）。", "",
              _md(e, ".1f"), ""]
    L += ["## 5. 限制", "",
          "- 3 倍 ETF 2009／2010 年以前、2 倍 2006 年以前為模擬；2000–02、2008 兩次大跌的槓桿數字全靠模擬（重疊期誤差見第 4 節）。",
          "- 股息預扣稅一律 30%，未計台灣端稅負；未計匯率；以收盤成交，未模擬跳空與盤前盤後。",
          "- Nasdaq 起算時 EMA200 只有約 200 日暖機。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--tag", default="20261210")
    a = ap.parse_args()
    raw = load_raw(Path(a.raw))
    res = compute(raw)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"us_r1_{a.tag}.md").write_text(report(res, raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print((out / f"us_r1_{a.tag}.md"))


if __name__ == "__main__":
    main()
