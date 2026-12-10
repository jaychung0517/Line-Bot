"""美股大盤研究第五輪：修正期曝險折衷（0／0.25／0.5／0.75／1 倍），並把 S&P 逐年挑中的參數套到 Nasdaq 2000 年起（含網路泡沫）。

底部一律要 B 持有（站回慢均線）才加碼；曝險用 1 倍＋3 倍湊，修正期曝險 < 1 時其餘放現金。
跨市場：S&P 每年只用 S&P 過去資料挑參數（1999 起），同一組參數當年套到 Nasdaq ——對 Nasdaq 完全是樣本外。
用法：python -m research_us.study5 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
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
from research_us.study4 import DDS, GRID_B, LEVERS

OUT_LEVELS = [0.0, 0.25, 0.5, 0.75, 1.0]
KEYS = ["ema_b", "band", "dd", "bottom_lever"]


def versions(dds=DDS) -> dict:
    out = {}
    for lv in OUT_LEVELS:
        out[lv] = {}
        for e, b, dd, bl in itertools.product(GRID_B["ema_b"], GRID_B["band"], dds, LEVERS):
            p = Params(use_i=False, ema_b=e, band=b, dd=dd, bottom_lever=bl, b_out_expo=lv)
            out[lv][_label(p, KEYS)] = p
    return out


def apply_picks(curves: dict, picks: pd.DataFrame) -> pd.DataFrame:
    """每年用 picks 指定的曲線當年報酬串接（報酬從該曲線前一年最後一日起算）。"""
    parts = []
    for y, k in zip(picks["年"], picks["選中"]):
        c = curves[k]
        yr = c["date"].str[:4]
        prev = c.loc[yr < y, "equity"]
        cy = c[yr == y]
        if cy.empty:
            continue
        eq = cy["equity"].to_numpy()
        base = prev.iloc[-1] if len(prev) else eq[0]          # 曲線第一年：從第一天起算
        parts.append(pd.DataFrame({"date": cy["date"].to_numpy(), "r": eq / np.r_[base, eq[:-1]] - 1}))
    ch = pd.concat(parts, ignore_index=True)
    return pd.DataFrame({"date": ch["date"], "equity": np.cumprod(1 + ch["r"].to_numpy())})


def compute(raw, dds=DDS):
    rets = {k: prepare(raw, k, calibrate(build(raw, k))) for k in ("SPX", "NDX")}
    res = {"hold": {k: hold(rets[k], "1x", START[k]) for k in rets}, "lv": {}}
    for lv, ps in versions(dds).items():
        spx = {lab: run(rets["SPX"], p, 3, START["SPX"], mix="1x3x")[["date", "equity"]] for lab, p in ps.items()}
        picks, spx_ch = walk_forward(spx, int(START["SPX"][:4]) + 5, 5, "calmar")
        del spx
        ndx = {lab: run(rets["NDX"], p, 3, START["NDX"], mix="1x3x")[["date", "equity"]] for lab, p in ps.items()}
        cross = apply_picks(ndx, picks[picks["年"] >= "2000"])
        _, ndx_own = walk_forward(ndx, int(START["NDX"][:4]) + 5, 5, "calmar")
        del ndx
        res["lv"][lv] = {"picks": picks, "spx": spx_ch, "ndx_cross": cross, "ndx_own": ndx_own}
    return res


COLS = ("| 修正期曝險 | 年化% | 最大回落% | 最差年% | 年化÷回落 | 2000–02 | 2008–09 | 2010–19 | 2020–21 | 2022 | 2023起 "
        "| 2020起年化% | 2020起回落% |")


def _line(name, c):
    d, d20 = describe(c), describe(_since(c, "2020"))
    cells = [d["年化%"], d["最大回落%"], d["最差年%"], d["年化÷回落"], d["2000–02"], d["2008–09"], d["2010–19"],
             d["2020–21"], d["2022"], d["2023起"], d20["年化%"], d20["最大回落%"]]
    return f"| {name} | " + " | ".join("—" if not np.isfinite(x) else f"{x:.2f}" for x in cells) + " |"


def _table(title, rows):
    return [title, "", COLS, "|---" + "|---:" * 12 + "|"] + [_line(n, c) for n, c in rows] + [""]


def report(res, last) -> str:
    L = ["# 美股大盤研究第五輪｜修正期曝險折衷＋Nasdaq 經過網路泡沫（2026-12-10）", "",
         f"> 資料至 {last}。平日 1 倍；B 出場時抱「修正期曝險」倍（其餘現金）；底部（一年高點跌 ≥dd、站回 EMA20，且 B 已站回）"
         "曝險 ＝ 底部倍數（1.5～3，用 1 倍＋3 倍湊）。每個修正期曝險各 1,008 組（ema_b 40～300、band 0～5%、dd 10～35%、倍數 1.5～3），"
         "每年只用過去 ≥5 年資料、依「年化 ÷ 回落」挑。", "",
         "**Nasdaq 2000 起**：每年直接用「S&P 當年挑中的參數」（S&P 只用自己過去資料挑），對 Nasdaq 完全是樣本外，且涵蓋 2000–02 網路泡沫。", ""]
    lvs = res["lv"]
    L += _table("## 1. S&P 500（1999 起，逐年滾動）",
                [("長抱 1 倍", _since(res["hold"]["SPX"], "1999"))] + [(f"{lv:g} 倍", lvs[lv]["spx"]) for lv in OUT_LEVELS])
    L += _table("## 2. Nasdaq 100（2000 起，套用 S&P 挑中的參數；含網路泡沫）",
                [("長抱 1 倍", _since(res["hold"]["NDX"], "2000"))] +
                [(f"{lv:g} 倍", lvs[lv]["ndx_cross"]) for lv in OUT_LEVELS])
    L += _table("## 3. Nasdaq 100（2005 起，Nasdaq 自己逐年挑，對照）",
                [("長抱 1 倍", _since(res["hold"]["NDX"], "2005"))] +
                [(f"{lv:g} 倍", lvs[lv]["ndx_own"]) for lv in OUT_LEVELS])
    hh = [("長抱 1 倍", half_half(_since(res["hold"]["SPX"], "2000"), _since(res["hold"]["NDX"], "2000")))]
    hh += [(f"{lv:g} 倍", half_half(_since(lvs[lv]["spx"], "2000"), lvs[lv]["ndx_cross"])) for lv in OUT_LEVELS]
    L += _table("## 4. 各半（2000 起：S&P 逐年滾動＋Nasdaq 套用 S&P 參數，每年初再平衡）", hh)
    L += ["## 5. S&P 每年選中的參數（各修正期曝險）", ""]
    for lv in OUT_LEVELS:
        L += [f"**修正期 {lv:g} 倍**", "", _md(lvs[lv]["picks"], ".1f"), ""]
    L += ["## 限制", "", "- 3 倍 ETF 2009／2010 年以前為模擬；股息預扣稅一律 30%；未計台灣端稅負與匯率；以收盤成交。",
          "- 參數範圍沿用第三、四輪（看過第二輪後才往外推）。", ""]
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
    p = out / f"us_r5_{a.tag}.md"
    p.write_text(report(compute(raw), raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
