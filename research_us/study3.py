"""美股大盤研究第三輪：平日 1 倍、修正現金、底部 1 倍＋3 倍；756 組一起逐年滾動（規格 2026-12-10-us-index-round3-design）。

用法：python -m research_us.study3 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.study import _md
from research_us.evaluate import START, describe, episodes, half_half, hold, prepare, run
from research_us.fetch import load_raw
from research_us.instruments import calibrate
from research_us.series import build
from research_us.signals import TW, Params
from research_us.study2 import GRID, _fmt, _label, _since, neighbors, stages, walk_forward

GRID3 = {"ema_b": [40, 60, 100, 150, 200, 250, 300], "band": [0.0, 0.01, 0.02, 0.03, 0.04, 0.05],
         "dd": [10.0, 15.0, 20.0, 25.0, 30.0, 35.0], "bottom_lever": [2.0, 2.5, 3.0]}
KEYS = list(GRID3)
NAMES = {"SPX": "S&P 500", "NDX": "Nasdaq 100"}
SCORES = (("calmar", "年化÷回落挑（主要）"), ("cagr", "年化挑（參考）"))


def combos() -> dict:
    out = {}
    for vals in itertools.product(*(GRID3[k] for k in KEYS)):
        p = Params(use_i=False, **dict(zip(KEYS, vals)))
        out[_label(p, KEYS)] = p
    return out


def combos_r2() -> dict:
    """第二輪架構（B＋I＋底部，1 倍＋2 倍＋3 倍），全部 2,160 組一起挑，用來消除分階段的事後高估。"""
    keys = list(GRID)
    out = {}
    for vals in itertools.product(*(GRID[k] for k in keys)):
        p = Params(**dict(zip(keys, vals)))
        out[_label(p, keys)] = p
    return out


def _light(c):
    return c[["date", "equity", "w_3x"]]


def _row(name, c):
    d = describe(c)
    return {"做法": name, "年化%": d["年化%"], "最大回落%": d["最大回落%"], "最差年%": d["最差年%"],
            "年化÷回落": d["年化÷回落"], "3倍時間%": d.get("3倍時間%", np.nan), "2000–02": d["2000–02"],
            "2008–09": d["2008–09"], "2010–19": d["2010–19"], "2020–21": d["2020–21"], "2022": d["2022"],
            "2023起": d["2023起"]}


def _short(c, y):
    d = describe(_since(c, y))
    return d["年化%"], d["最大回落%"]


def compute(raw):
    res = {}
    for k in ("SPX", "NDX"):
        rets = prepare(raw, k, calibrate(build(raw, k)))
        params = combos()
        curves = {lab: run(rets, p, 3, START[k], mix="1x3x") for lab, p in params.items()}
        fy = int(START[k][:4]) + 5
        wf = {s: walk_forward(curves, fy, 5, s) for s, _ in SCORES}
        r2 = stages(rets, START[k])[-1][1]
        r2j = {lab: _light(run(rets, p, 3, START[k])) for lab, p in combos_r2().items()}
        r2j_wf = walk_forward(r2j, fy, 5, "calmar")
        del r2j
        full = pd.DataFrame([{**{kk: getattr(params[lab], kk) for kk in KEYS}, "組合": lab,
                              **{c: describe(cv)[c] for c in ("年化%", "最大回落%", "最差年%", "年化÷回落", "3倍時間%")}}
                             for lab, cv in curves.items()])
        res[k] = {"curves": curves, "params": params, "wf": wf, "fy": fy, "full": full,
                  "r2": walk_forward(r2, fy, 5, "calmar"), "r2j": r2j_wf, "tw": run(rets, TW, 2, START[k]),
                  "hold": hold(rets, "1x", START[k]), "hold3": hold(rets, "3x", START[k])}
    return res


def _rows(r, fy):
    rows = [("長抱 1 倍", _since(r["hold"], fy)), ("長抱 3 倍", _since(r["hold3"], fy)),
            ("第一輪 台股參數", _since(r["tw"], fy)), ("第二輪 B＋I＋底部（分三階段挑，有事後高估）", r["r2"][1]),
            ("第二輪架構、2,160 組一起挑（消除事後高估）", r["r2j"][1])]
    rows += [(f"第三輪｜{txt}", r["wf"][s][1]) for s, txt in SCORES]
    return rows


def report(res, last) -> str:
    L = ["# 美股大盤研究第三輪｜平日 1 倍、修正現金、底部 3 倍（2026-12-10）", "",
         f"> 資料至 {last}。B 持有時 100% 1 倍；B 出場 100% 現金；底部（一年高點跌 ≥dd 後站回 EMA20，回到前高或跌破段內低點結束）"
         "曝險 ＝ 底部倍數，一律用 1 倍＋3 倍湊：3 倍 ＝ (E−1)/2（底部 3 倍 ＝ 100% 3 倍 ETF）。成本、時點、稅與前兩輪相同。",
         "", "## 0. 參數範圍（756 組，每年同時從全部組合中挑，沒有分階段）", "",
         "| 參數 | 試的值 | 台股值 |", "|---|---|---|"]
    for k, v in GRID3.items():
        L.append(f"| {k} | {', '.join(f'{x:g}' for x in v)} | {getattr(TW, k):g} |")
    L += ["", "逐年滾動：每年只用過去 ≥5 年資料挑，主要依據「年化 ÷ 回落」（分母最小 1）；「年化挑」列參考。"
          "另把第二輪的架構（B＋I＋底部，2,160 組）也改成每年一起挑，看第二輪分三階段的成績有多少是事後高估。", ""]
    for k in ("SPX", "NDX"):
        r = res[k]
        fy = str(r["fy"])
        rows = _rows(r, fy)
        L += [f"## {NAMES[k]}", "", f"### 逐年滾動（{fy} 起，同期並排）", "",
              _md(_fmt(pd.DataFrame([_row(n, c) for n, c in rows]))), "",
              "### 2020 年後（範圍是看過第二輪才往外推的，這段用來檢查高估）", "",
              "| 做法 | 2020 起年化% | 2020 起回落% |", "|---|---:|---:|"]
        for n, c in rows:
            a, d = _short(c, "2020")
            L.append(f"| {n} | {a:.2f} | {d:.2f} |")
        L += ["", "### 每年選中的參數（第三輪，年化÷回落挑）", "", _md(r["wf"]["calmar"][0], ".1f"), "",
              "### 每年選中的參數（第二輪架構、一起挑）", "", _md(r["r2j"][0], ".1f"), ""]
        full = r["full"].sort_values("年化÷回落", ascending=False).reset_index(drop=True)
        best = full.iloc[0]
        nb = neighbors(r["full"], {kk: best[kk] for kk in KEYS}, KEYS)
        edge = [kk for kk in KEYS if best[kk] in (min(GRID3[kk]), max(GRID3[kk]))]
        L += ["### 全期前 10 組（依年化÷回落；全期會高估，僅參考）", "",
              _md(_fmt(full.head(10).drop(columns="組合"))), "",
              f"**全期最佳**：{best['組合']}；相鄰參數如下"
              + (f"；{'、'.join(edge)} 在範圍邊緣" if edge else "；沒有參數在範圍邊緣") + "。", "", _md(nb), ""]
        cur = r["wf"]["calmar"][0]["選中"].iloc[-1]
        ep = episodes(r["curves"][cur])
        L += [f"### 底部加碼每一段（今年選中的 {cur}）", "", _md(ep) if len(ep) else "（無）", ""]
    fy = str(max(res["SPX"]["fy"], res["NDX"]["fy"]))
    L += ["## 各半（兩個指數各自逐年滾動，每年初再平衡）", "",
          "| 做法 | 年化% | 最大回落% | 2020 起年化% | 2020 起回落% |", "|---|---:|---:|---:|---:|"]
    pairs = [("長抱 1 倍", "hold"), ("第一輪 台股參數", "tw")]
    for n, key in pairs:
        h = half_half(_since(res["SPX"][key], fy), _since(res["NDX"][key], fy))
        d = describe(h)
        a, dd = _short(h, "2020")
        L.append(f"| {n} | {d['年化%']:.2f} | {d['最大回落%']:.2f} | {a:.2f} | {dd:.2f} |")
    for n, get in (("第二輪（分三階段挑）", lambda r: r["r2"][1]),
                   ("第二輪架構、一起挑", lambda r: r["r2j"][1]),
                   ("第三輪（年化÷回落挑）", lambda r: r["wf"]["calmar"][1]),
                   ("第三輪（年化挑）", lambda r: r["wf"]["cagr"][1])):
        h = _since(half_half(get(res["SPX"]), get(res["NDX"])), fy)
        d = describe(h)
        a, dd = _short(h, "2020")
        L.append(f"| {n} | {d['年化%']:.2f} | {d['最大回落%']:.2f} | {a:.2f} | {dd:.2f} |")
    L += ["", "## 限制", "",
          "- 參數範圍是看過第二輪結果才往外推的；逐年滾動每年只用過去資料，但範圍本身的選擇仍有一點事後成分（見 2020 年後表）。",
          "- 3 倍 ETF 2009／2010 年以前為模擬（重疊期年度誤差約 1 個百分點）。",
          "- 股息預扣稅一律 30%；未計台灣端稅負與匯率；以收盤成交，未模擬跳空。", ""]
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
    p = out / f"us_r3_{a.tag}.md"
    p.write_text(report(res, raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
