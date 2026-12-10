"""美股大盤研究第二輪：美股參數＋3 倍（規格 §9 第二輪）。

三階段挑參數（每階段只動一類，其餘用前一階段全期年化最高的組）：B（ema_b × band）→ I（target × cap）→ 底部（dd × bottom_lever）。
逐年滾動：每年只用過去 ≥5 年資料挑，一條用年化挑（主要依據）、一條用年化÷回落挑（對照）。
曝險上限 3：E 介於 2～3 → 2 倍 ＝ 3−E、3 倍 ＝ E−2。
用法：python -m research_us.study2 --raw RAW_DIR --out-dir research_us/reports [--tag 20261210]
"""
import argparse
import itertools
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from research_index.engine import metrics
from research_index.study import _md
from research_us.evaluate import START, describe, episodes, half_half, hold, prepare, run
from research_us.fetch import load_raw
from research_us.instruments import calibrate
from research_us.series import build
from research_us.signals import TW, Params

GRID = {"ema_b": [40, 60, 100, 150, 200], "band": [0.0, 0.01, 0.02, 0.03],
        "target": [15.0, 20.0, 25.0], "cap": [1.5, 2.0, 3.0],
        "dd": [15.0, 20.0, 25.0, 30.0], "bottom_lever": [2.0, 2.5, 3.0]}
STAGES = [("B", ["ema_b", "band"]), ("I", ["target", "cap"]), ("底部", ["dd", "bottom_lever"])]
NAMES = {"SPX": "S&P 500", "NDX": "Nasdaq 100"}
UNRELIABLE_GAP = 3.0


def _cagr_dd(eq: np.ndarray) -> tuple[float, float]:
    """同 research_index.engine.metrics：年化 ＝ (末/首)^(252/n) − 1（%）、最大回落（%）。"""
    cagr = ((eq[-1] / eq[0]) ** (252 / len(eq)) - 1) * 100
    return cagr, (eq / np.maximum.accumulate(eq) - 1).min() * 100


def walk_forward(curves: dict, first_year: int, min_years: int = 5, score: str = "cagr"):
    """每年 Y 只用 Y 以前的資料挑分數最高者（score：cagr 或 cagr÷max(|回落|,1)），串接 Y 年樣本外報酬。"""
    first = next(iter(curves.values()))
    yr = first["date"].str[:4].to_numpy()
    years = sorted(set(yr))
    eqs = {k: c["equity"].to_numpy(float) for k, c in curves.items()}
    yrs = {k: c["date"].str[:4].to_numpy() for k, c in curves.items()}
    uyrs = {k: np.unique(v) for k, v in yrs.items()}
    rows, parts = [], []
    for y in years:
        if int(y) < first_year:
            continue
        best, best_k = -np.inf, None
        for k, eq in eqs.items():
            n = int(np.searchsorted(yrs[k], y))
            if n == 0 or int(np.searchsorted(uyrs[k], y)) < min_years:
                continue
            cagr, dd = _cagr_dd(eq[:n])
            sc = cagr if score == "cagr" else cagr / max(abs(dd), 1.0)
            if np.isfinite(sc) and sc > best:
                best, best_k = sc, k
        if best_k is None:
            continue
        c = curves[best_k]
        n = int(np.searchsorted(yrs[best_k], y))
        m = yrs[best_k] == y
        eq = eqs[best_k][m]
        part = pd.DataFrame({"date": c["date"].to_numpy()[m], "r": eq / np.r_[eqs[best_k][n - 1], eq[:-1]] - 1})
        if "w_3x" in c:
            part["w_3x"] = c["w_3x"].to_numpy()[m]
        parts.append(part)
        rows.append({"年": y, "選中": best_k, "當年%": (eq[-1] / eqs[best_k][n - 1] - 1) * 100})
    if not parts:
        return pd.DataFrame(columns=["年", "選中", "當年%"]), pd.DataFrame(columns=["date", "equity"])
    ch = pd.concat(parts, ignore_index=True)
    ch["equity"] = np.cumprod(1 + ch.pop("r").to_numpy())
    return pd.DataFrame(rows), ch[["date", "equity"] + (["w_3x"] if "w_3x" in ch else [])]


def _label(p: Params, keys) -> str:
    return "、".join(f"{k}={getattr(p, k):g}" for k in keys)


def stages(rets, start, max_lever=3):
    """回傳 [(階段名, {標籤: 曲線}, 選定 Params, {標籤: Params})]。"""
    out, base = [], TW
    for name, keys in STAGES:
        curves, params = {}, {}
        for vals in itertools.product(*(GRID[k] for k in keys)):
            p = replace(base, **dict(zip(keys, vals)))
            lab = _label(p, keys)
            curves[lab], params[lab] = run(rets, p, max_lever, start), p
        best = max(curves, key=lambda k: metrics(curves[k])["cagr"])
        base = params[best]
        out.append((name, curves, base, params))
    return out


def neighbors(table: pd.DataFrame, best: dict, keys: list) -> pd.DataFrame:
    sel = np.logical_and.reduce([table[k] == best[k] for k in keys])
    best_cagr = float(table.loc[sel, "年化%"].iloc[0]) if sel.any() else np.nan
    rows = []
    for k in keys:
        axis = sorted(table[k].unique())
        i = axis.index(best[k])
        for j in (i - 1, i + 1):
            if 0 <= j < len(axis):
                m = np.logical_and.reduce([table[o] == (axis[j] if o == k else best[o]) for o in keys])
                r = table[m].iloc[0]
                rows.append({"參數": k, "值": axis[j], "年化%": r["年化%"], "最大回落%": r["最大回落%"],
                             "與選中差": r["年化%"] - best_cagr})
    return pd.DataFrame(rows, columns=["參數", "值", "年化%", "最大回落%", "與選中差"])


def _stage_table(curves, params, keys):
    rows = []
    for lab, c in curves.items():
        d = describe(c)
        rows.append({**{k: getattr(params[lab], k) for k in keys}, "年化%": d["年化%"], "最大回落%": d["最大回落%"],
                     "最差年%": d["最差年%"], "年化÷回落": d["年化÷回落"], "3倍時間%": d.get("3倍時間%", np.nan)})
    return pd.DataFrame(rows).sort_values("年化%", ascending=False).reset_index(drop=True)


def _row(name, c):
    d = describe(c)
    return {"做法": name, "年化%": d["年化%"], "最大回落%": d["最大回落%"], "最差年%": d["最差年%"],
            "年化÷回落": d["年化÷回落"], "2000–02": d["2000–02"], "2008–09": d["2008–09"],
            "2010–19": d["2010–19"], "2020–21": d["2020–21"], "2022": d["2022"], "2023起": d["2023起"]}


def _since(c, y):
    c = c[c["date"] >= y].reset_index(drop=True)
    return c.assign(equity=c["equity"] / c["equity"].iloc[0])


def compute(raw):
    res = {}
    for k in ("SPX", "NDX"):
        df = build(raw, k)
        rets = prepare(raw, k, calibrate(df))
        st = stages(rets, START[k])
        fy = int(START[k][:4]) + 5
        wf = {}
        for name, curves, _, _ in st:
            wf[name] = {s: walk_forward(curves, fy, 5, s) for s in ("cagr", "calmar")}
        res[k] = {"rets": rets, "stages": st, "wf": wf, "first_year": fy,
                  "tw": run(rets, TW, 2, START[k]), "hold": hold(rets, "1x", START[k]),
                  "hold3": hold(rets, "3x", START[k])}
    return res


def _fmt(t: pd.DataFrame) -> pd.DataFrame:
    return t.astype(object).where(t.notna(), "—")


def report(res, last) -> str:
    L = ["# 美股大盤研究第二輪｜美股參數＋3 倍（2026-12-10）", "",
         f"> 資料至 {last}。成本、時點、稅與第一輪相同。曝險上限 3：E 介於 1～2 → 1 倍＋2 倍；2～3 → 2 倍 ＝ 3−E、3 倍 ＝ E−2（全額投入、不留現金）。",
         "", "## 0. 參數範圍（事先固定）", "",
         "| 參數 | 試的值 | 台股值 |", "|---|---|---|"]
    for k, v in GRID.items():
        L.append(f"| {k} | {', '.join(f'{x:g}' for x in v)} | {getattr(TW, k):g} |")
    L += ["", "三階段：先挑 B（I、底部用台股值）→ 固定 B 挑 I → 固定 B、I 挑底部；每階段固定用前一階段**全期年化最高**的組。"
          "逐年滾動在每個階段各自跑；主要結論看第 3 階段（底部）。", ""]
    for k in ("SPX", "NDX"):
        r = res[k]
        fy = str(r["first_year"])
        L += [f"## {NAMES[k]}", "", f"### 逐年滾動（{fy} 起，與同期對照並排）", ""]
        rows = [_row("長抱 1 倍", _since(r["hold"], fy)), _row("長抱 3 倍", _since(r["hold3"], fy)),
                _row("第一輪 台股參數（上限 2 倍）", _since(r["tw"], fy))]
        for name, _, _, _ in r["stages"]:
            for s, txt in (("cagr", "年化挑"), ("calmar", "年化÷回落挑")):
                rows.append(_row(f"階段 {name}｜{txt}", r["wf"][name][s][1]))
        L += [_md(_fmt(pd.DataFrame(rows))), ""]
        name, curves, chosen, params = r["stages"][-1]
        L += ["### 每年選中的參數（第 3 階段）", ""]
        for s, txt in (("cagr", "年化挑"), ("calmar", "年化÷回落挑")):
            L += [f"**{txt}**", "", _md(r["wf"][name][s][0], ".1f"), ""]
        L += ["### 全期最佳參數 vs 台股參數", "", "| 參數 | 台股 | 美股（全期年化最高） |", "|---|---:|---:|"]
        for kk in GRID:
            L.append(f"| {kk} | {getattr(TW, kk):g} | {getattr(chosen, kk):g} |")
        d = describe(curves[_label(chosen, STAGES[-1][1])])
        L += ["", f"全期最佳一組：年化 {d['年化%']:.2f}%、最大回落 {d['最大回落%']:.2f}%、最差年 {d['最差年%']:.2f}%、"
              f"3 倍時間 {d.get('3倍時間%', 0):.1f}%（全期會高估，僅參考）。", ""]
        L += ["### 參數穩不穩（選中組旁邊的值）", ""]
        for (sname, keys), (_, cv, ch, pr) in zip(STAGES, r["stages"]):
            tab = _stage_table(cv, pr, keys)
            nb = neighbors(tab, {kk: getattr(ch, kk) for kk in keys}, keys)
            best = tab.iloc[0]["年化%"]
            flag = "不可靠" if len(nb) and (nb["與選中差"] <= -UNRELIABLE_GAP).all() else "穩定"
            edge = [kk for kk in keys if getattr(ch, kk) in (min(GRID[kk]), max(GRID[kk]))]
            note = f"；{'、'.join(edge)} 在範圍邊緣（範圍外的值沒有測，最佳值可能在範圍外）" if edge else ""
            L += [f"**階段 {sname}**：選中 {_label(ch, keys)}（年化 {best:.2f}%）→ {flag}{note}", "", _md(nb), ""]
        L += ["### 各階段全部組合（全期會高估，僅參考）", ""]
        for (sname, keys), (_, cv, _, pr) in zip(STAGES, r["stages"]):
            L += [f"**階段 {sname}**", "", _md(_fmt(_stage_table(cv, pr, keys))), ""]
        ep = episodes(curves[_label(chosen, STAGES[-1][1])])
        L += ["### 底部加碼每一段（全期最佳一組）", "", _md(ep) if len(ep) else "（無）", ""]
    L += ["## 各半（兩個指數各自用第 3 階段「年化挑」的逐年滾動結果，每年初再平衡）", ""]
    fy = str(max(res["SPX"]["first_year"], res["NDX"]["first_year"]))
    hh = half_half(res["SPX"]["wf"]["底部"]["cagr"][1], res["NDX"]["wf"]["底部"]["cagr"][1])
    rows = [_row("長抱 1 倍 各半", half_half(_since(res["SPX"]["hold"], fy), _since(res["NDX"]["hold"], fy))),
            _row("台股參數 各半", half_half(_since(res["SPX"]["tw"], fy), _since(res["NDX"]["tw"], fy))),
            _row("美股參數逐年滾動 各半", _since(hh, fy))]
    L += [_md(_fmt(pd.DataFrame(rows))), ""]
    L += ["## 限制", "",
          "- 前兩階段的選定用了全期資料，第 3 階段的逐年滾動仍略為高估（和台股第四到六輪做法相同）。",
          "- 3 倍 ETF 2009／2010 年以前為模擬；2000–02、2008 的 3 倍數字全靠模擬（重疊期年度誤差約 1 個百分點）。",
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
    p = out / f"us_r2_{a.tag}.md"
    p.write_text(report(res, raw["SPY"]["date"].iloc[-1]), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
