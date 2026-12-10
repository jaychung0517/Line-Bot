"""美股大盤研究第四輪：修正期改抱 1 倍（長抱 1 倍，只在底部轉槓桿 1.5／2／2.5／3 倍），與修正期現金版比較。

三個版本，都用 1 倍＋3 倍湊曝險，每年從各自全部組合中一起挑（年化÷回落為主）：
  現金版   ：B 出場全現金，底部（需 B 持有）加碼——第三輪架構，底部倍數加 1.5
  B閘門版  ：B 出場仍抱 1 倍；底部仍要等 B 站回才加碼
  不看B版  ：永遠抱 1 倍；底部只看「一年高點跌 ≥dd 後站回 EMA20」
用法：python -m research_us.study4 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.study import _md
from research_us.evaluate import START, describe, half_half, hold, prepare, run
from research_us.fetch import load_raw
from research_us.instruments import calibrate
from research_us.series import build
from research_us.signals import Params
from research_us.study2 import _label, _since, walk_forward

LEVERS = [1.5, 2.0, 2.5, 3.0]
GRID_B = {"ema_b": [40, 60, 100, 150, 200, 250, 300], "band": [0.0, 0.01, 0.02, 0.03, 0.04, 0.05]}
DDS = [10.0, 15.0, 20.0, 25.0, 30.0, 35.0]
NAMES = {"SPX": "S&P 500", "NDX": "Nasdaq 100"}
VTXT = {"現金版": "修正期現金（第三輪架構）", "B閘門版": "修正期抱 1 倍、底部等站回慢均線",
        "不看B版": "永遠抱 1 倍、底部直接加碼"}


def variants() -> dict:
    out = {"現金版": {}, "B閘門版": {}, "不看B版": {}}
    for e, b, dd, lv in itertools.product(GRID_B["ema_b"], GRID_B["band"], DDS, LEVERS):
        for name, extra in (("現金版", {}), ("B閘門版", {"b_out_expo": 1.0})):
            p = Params(use_i=False, ema_b=e, band=b, dd=dd, bottom_lever=lv, **extra)
            out[name][_label(p, ["ema_b", "band", "dd", "bottom_lever"])] = p
    for dd, lv in itertools.product(DDS, LEVERS):
        p = Params(use_i=False, use_b=False, dd=dd, bottom_lever=lv)
        out["不看B版"][_label(p, ["dd", "bottom_lever"])] = p
    return out


def _d(c, y=None):
    d = describe(_since(c, y) if y else c)
    return d


def compute(raw):
    res = {}
    for k in ("SPX", "NDX"):
        rets = prepare(raw, k, calibrate(build(raw, k)))
        fy = int(START[k][:4]) + 5
        r = {"fy": fy, "hold": hold(rets, "1x", START[k]), "wf": {}}
        for name, ps in variants().items():
            curves = {lab: run(rets, p, 3, START[k], mix="1x3x")[["date", "equity", "w_3x"]] for lab, p in ps.items()}
            r["wf"][name] = {s: walk_forward(curves, fy, 5, s) for s in ("calmar", "cagr")}
        res[k] = r
    return res


HDR = ("| 做法 | 年化% | 最大回落% | 最差年% | 年化÷回落 | 3倍時間% | 2000–02 | 2008–09 | 2010–19 | 2020–21 | 2022 | 2023起 "
       "| 2020起年化% | 2020起回落% |")


def _line(name, c):
    d, d20 = _d(c), _d(c, "2020")
    cells = [d["年化%"], d["最大回落%"], d["最差年%"], d["年化÷回落"], d.get("3倍時間%", np.nan), d["2000–02"],
             d["2008–09"], d["2010–19"], d["2020–21"], d["2022"], d["2023起"], d20["年化%"], d20["最大回落%"]]
    return f"| {name} | " + " | ".join("—" if not np.isfinite(x) else f"{x:.2f}" for x in cells) + " |"


def report(res, last) -> str:
    L = ["# 美股大盤研究第四輪｜修正期改抱 1 倍、只在底部轉槓桿（2026-12-10）", "",
         f"> 資料至 {last}。三個版本都用 1 倍＋3 倍湊曝險（3 倍 ＝ (E−1)/2），底部倍數 1.5／2／2.5／3。"
         "每年只用過去 ≥5 年資料、從各版本全部組合中一起挑；主要依據「年化 ÷ 回落」，「年化」挑列參考。成本、時點、稅同前。", "",
         "| 版本 | 修正期（B 出場） | 底部加碼條件 | 組數 |", "|---|---|---|---:|",
         "| 現金版 | 全現金 | 一年高點跌 ≥dd、站回 EMA20，且 B 持有 | 1,008 |",
         "| B閘門版 | 抱 1 倍 | 同上（要等站回慢均線） | 1,008 |",
         "| 不看B版 | 抱 1 倍（沒有 B） | 一年高點跌 ≥dd、站回 EMA20 | 24 |", "",
         "參數：ema_b 40～300、band 0～5%、dd 10～35%、底部倍數 1.5～3（不看B版只有 dd 與倍數）。", ""]
    for k in ("SPX", "NDX"):
        r = res[k]
        fy = str(r["fy"])
        L += [f"## {NAMES[k]}（{fy} 起，逐年滾動）", "", HDR, "|---" + "|---:" * 13 + "|",
              _line("長抱 1 倍", _since(r["hold"], fy))]
        for s, txt in (("calmar", "年化÷回落挑"), ("cagr", "年化挑")):
            for name in VTXT:
                L.append(_line(f"{name}｜{txt}", r["wf"][name][s][1]))
        L += [""]
        for name in VTXT:
            L += [f"### 每年選中（{name}，年化÷回落挑）", "", _md(r["wf"][name]["calmar"][0], ".1f"), ""]
    fy = str(max(res["SPX"]["fy"], res["NDX"]["fy"]))
    L += ["## 各半（兩個指數各自逐年滾動，每年初再平衡）", "", HDR, "|---" + "|---:" * 13 + "|",
          _line("長抱 1 倍", half_half(_since(res["SPX"]["hold"], fy), _since(res["NDX"]["hold"], fy)))]
    for s, txt in (("calmar", "年化÷回落挑"), ("cagr", "年化挑")):
        for name in VTXT:
            L.append(_line(f"{name}｜{txt}", _since(half_half(res["SPX"]["wf"][name][s][1],
                                                               res["NDX"]["wf"][name][s][1]), fy)))
    L += ["", "## 限制", "", "- 3 倍 ETF 2009／2010 年以前為模擬；股息預扣稅一律 30%；未計台灣端稅負與匯率；以收盤成交。",
          "- 參數範圍沿用第三輪（看過第二輪後才往外推），2020 年後欄位用來檢查高估。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--tag", default="20261210")
    a = ap.parse_args()
    raw = load_raw(Path(a.raw))
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"us_r4_{a.tag}.md"
    p.write_text(report(compute(raw), raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
