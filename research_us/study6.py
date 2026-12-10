"""美股大盤研究第六輪：底部跌幅門檻至少 20%（結構性安全規則）＋壓力測試。

1. 與第五輪相同的設定（修正期 0～1 倍、底部要 B 站回、1 倍＋3 倍、年化÷回落逐年挑、Nasdaq 2000 起套 S&P 參數），
   只把底部跌幅門檻限制在 20／25／30／35%，與不限制（10～35%）並排。
2. 壓力測試：各版本用「S&P 今年選中的參數」跑 2000–02、2007–09、2020、2022 四段大跌（S&P 與 Nasdaq）。
   這些參數是用包含這些大跌的資料挑出來的，結果偏樂觀。
用法：python -m research_us.study6 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_us.evaluate import START, describe, half_half, hold, prepare, run
from research_us.fetch import load_raw
from research_us.instruments import calibrate
from research_us.series import build
from research_us.study2 import _since
from research_us.study4 import DDS
from research_us.study5 import OUT_LEVELS, compute, versions

DD_MIN20 = [20.0, 25.0, 30.0, 35.0]
CRASHES = [("2000–02 網路泡沫", "2000-01-01", "2002-12-31"), ("2007–09 金融海嘯", "2007-07-01", "2009-06-30"),
           ("2020 疫情", "2020-02-01", "2020-06-30"), ("2022 升息", "2022-01-01", "2022-12-31")]


def window_stats(c: pd.DataFrame, a: str, b: str) -> tuple[float, float]:
    """窗口報酬（從窗口前一日收盤起算）與窗口內最大回落，%。"""
    before = c[c["date"] < a]
    inside = c[(c["date"] >= a) & (c["date"] <= b)]
    eq = inside["equity"].to_numpy()
    if len(before):
        eq = np.r_[before["equity"].iloc[-1], eq]
    return (eq[-1] / eq[0] - 1) * 100, (eq / np.maximum.accumulate(eq) - 1).min() * 100


def _cmp_line(name, a, b):
    da, db = describe(a), describe(b)
    a20, b20 = describe(_since(a, "2020")), describe(_since(b, "2020"))
    return (f"| {name} | {da['年化%']:.2f} | {da['最大回落%']:.2f} | {db['年化%']:.2f} | {db['最大回落%']:.2f} | "
            f"{a20['年化%']:.2f} | {b20['年化%']:.2f} | {b20['最大回落%']:.2f} |")


def _cmp(title, rows):
    return [title, "", "| 修正期曝險 | 不限 年化% | 不限 回落% | ≥20% 年化% | ≥20% 回落% | 2020起 不限 | 2020起 ≥20% | 2020起 ≥20% 回落 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"] + [_cmp_line(n, a, b) for n, a, b in rows] + [""]


def stress(raw, res, label, dds):
    """用各版本 S&P 今年選中的參數，跑四段大跌。"""
    rets = {k: prepare(raw, k, calibrate(build(raw, k))) for k in ("SPX", "NDX")}
    L = [f"### {label}", "", "| 版本（今年選中參數） | 指數 | " + " | ".join(f"{n} 報酬%／回落%" for n, _, _ in CRASHES) + " |",
         "|---|---|" + "---:|" * len(CRASHES)]
    for k in ("SPX", "NDX"):
        h = hold(rets[k], "1x", START[k])
        L.append(f"| 長抱 1 倍 | {k} | " + " | ".join("{:.1f}／{:.1f}".format(*window_stats(h, a, b))
                                                        for _, a, b in CRASHES) + " |")
    for lv in OUT_LEVELS:
        pick = res["lv"][lv]["picks"]["選中"].iloc[-1]
        p = versions(dds)[lv][pick]
        for k in ("SPX", "NDX"):
            c = run(rets[k], p, 3, START[k], mix="1x3x")
            cells = []
            for _, a, b in CRASHES:
                r, d = window_stats(c, a, b)
                cells.append(f"{r:.1f}／{d:.1f}")
            L.append(f"| 修正期 {lv:g} 倍：{pick} | {k} | " + " | ".join(cells) + " |")
    return L + [""]


def report(raw, r_all, r_20, last) -> str:
    L = ["# 美股大盤研究第六輪｜底部跌幅門檻 ≥20%＋壓力測試（2026-12-10）", "",
         f"> 資料至 {last}。設定同第五輪，只比較底部跌幅門檻「不限（10～35%）」與「至少 20%（20～35%）」。"
         "Nasdaq 與各半從 2000 年起，Nasdaq 每年套用 S&P 當年挑中的參數（樣本外、含網路泡沫）。", ""]
    h = {k: hold(prepare(raw, k, calibrate(build(raw, k))), "1x", START[k]) for k in ("SPX", "NDX")}
    for title, key, start in (("## 1. S&P 500（1999 起）", "spx", "1999"), ("## 2. Nasdaq 100（2000 起，套 S&P 參數）", "ndx_cross", "2000")):
        k = "SPX" if key == "spx" else "NDX"
        rows = [("長抱 1 倍", _since(h[k], start), _since(h[k], start))]
        rows += [(f"{lv:g} 倍", r_all["lv"][lv][key], r_20["lv"][lv][key]) for lv in OUT_LEVELS]
        L += _cmp(title, rows)
    hh = half_half(_since(h["SPX"], "2000"), _since(h["NDX"], "2000"))
    rows = [("長抱 1 倍", hh, hh)]
    for lv in OUT_LEVELS:
        f = lambda r: half_half(_since(r["lv"][lv]["spx"], "2000"), r["lv"][lv]["ndx_cross"])
        rows.append((f"{lv:g} 倍", f(r_all), f(r_20)))
    L += _cmp("## 3. 各半（2000 起）", rows)
    L += ["## 4. S&P 每年選中的參數（底部門檻 ≥20%）", ""]
    from research_index.study import _md
    for lv in OUT_LEVELS:
        L += [f"**修正期 {lv:g} 倍**", "", _md(r_20["lv"][lv]["picks"], ".1f"), ""]
    L += ["## 5. 壓力測試：今年選中的參數跑過去四段大跌（偏樂觀：參數是用含這些大跌的資料挑的）", ""]
    L += stress(raw, r_20, "底部門檻 ≥20%", DD_MIN20)
    L += stress(raw, r_all, "底部門檻不限", DDS)
    L += ["## 限制", "", "- 3 倍 ETF 2009／2010 年以前為模擬；股息預扣稅一律 30%；未計台灣端稅負與匯率；以收盤成交。",
          "- 「至少 20%」是看過第五輪結果後提出的規則，理由是邏輯（跌 10% 屬一般修正），但仍有一點事後成分。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--tag", default="20261210")
    a = ap.parse_args()
    raw = load_raw(Path(a.raw))
    r_all = compute(raw)
    r_20 = compute(raw, DD_MIN20)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"us_r6_{a.tag}.md"
    p.write_text(report(raw, r_all, r_20, raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
