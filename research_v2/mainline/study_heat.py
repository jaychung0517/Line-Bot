"""產業熱度與績效：熱門族群的訊號是否比較好？（2026-12-07，使用者要求的專題）

預先宣告（看結果前就固定，不依結果調整）：
  熱度 A＝產業成交值占同市場比例 ÷ 自己過去 60 日中位數；熱度 B＝產業近 20 日報酬（成交值加權）− 大盤近 20 日報酬；
  熱度 C＝近 5 日同產業爆量紅 K 家數。全部取訊號日前一個交易日（T−1）的值，不偷看當天。
  標籤：熱門＝A ≥ 1.5 且 B > 0；冷門＝A < 0.8 且 B < 0；其餘為普通。
比較的訊號與出場（保守成本）：
  R1C1（研究卡 1）：停損 −10%／停利 +20%（SL10_TP20），隔日開盤進場且開盤不高於前收。
  R2A、R2B：T 收盤限價、持有 30 日（LIMIT_TC｜H30）。
  全部爆量事件與各型態：隔日開盤進場、持有 20 日（H20）。
超額＝該筆報酬 − 同月份全部爆量事件（同出場方式）的平均，用來扣掉大盤時機的影響。
用法：python -m research_v2.mainline.study_heat --build BUILD_DIR --r2 R2_DIR --out report.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

HOT_A, COLD_A = 1.5, 0.8
LABELS = ["熱門", "普通", "冷門"]
PATTERNS = {"low_base": "低檔打底", "spring_reclaim": "彈簧（破底翻）", "bullish_fvg": "FVG",
            "prior_20d_breakout": "突破 20 日高", "prior_52w_breakout": "突破 52 週高",
            "breakout_momentum": "動能突破", "support_resistance_flip": "支撐壓力互換", "ath": "歷史新高",
            "pattern_none": "無型態"}


def label(a: pd.Series, b: pd.Series) -> pd.Series:
    out = pd.Series("普通", index=a.index)
    out[(a >= HOT_A) & (b > 0)] = "熱門"
    out[(a < COLD_A) & (b < 0)] = "冷門"
    out[a.isna() | b.isna()] = "未知"
    return out


def _net(tr: pd.DataFrame, ev_ids: pd.Series, exit_id: str, entry: str | None = None) -> pd.Series:
    t = tr[(tr["cost"] == "cons") & (tr["exit_id"] == exit_id) & (tr["status"] == "OK")]
    if entry is not None:
        t = t[t["entry"] == entry]
    return ev_ids.map(t.set_index("ev_id")["net_pct"])


def load(build: Path, r2: Path):
    ev = pd.read_parquet(build / "events_features.parquet")
    ev = ev[ev["first_in_20d"] & ~ev["censored"] & (ev["entry_status"] == "OK")].reset_index(drop=True)
    tr = pd.read_parquet(build / "trades.parquet", columns=["ev_id", "cost", "exit_id", "status", "net_pct"])
    ev["h20"] = _net(tr, ev["ev_id"], "H20")
    ev["sl10tp20"] = _net(tr, ev["ev_id"], "SL10_TP20")
    del tr
    r = pd.read_parquet(r2 / "events_r2.parquet")
    r = r[r["first_in_20d"] & ~r["censored60"]].reset_index(drop=True)
    t2 = pd.read_parquet(r2 / "trades_r2.parquet", columns=["ev_id", "entry", "cost", "exit_id", "status", "net_pct"])
    r["lim_h30"] = _net(t2, r["ev_id"], "H30", "LIMIT_TC")
    for d in (ev, r):
        d["heat"] = label(d["heat_a"], d["heat_b_vw"])
        d["month"] = d["date"].str[:7]
    return ev, r


def with_excess(base: pd.DataFrame, col: str) -> pd.Series:
    """同月份全部爆量事件（同出場方式）的平均。"""
    return base.groupby("month")[col].transform("mean")


def stats(d: pd.DataFrame, col: str) -> dict:
    v = d[col].dropna()
    if not len(v):
        return {"n": 0}
    srt = np.sort(v.to_numpy())
    k = int(len(srt) * 0.05)
    yr = d.dropna(subset=[col]).groupby("year")[col].mean()
    return {"n": len(v), "mean": v.mean(), "median": v.median(), "win": (v > 0).mean(),
            "drop5": srt[: len(srt) - k].mean() if len(srt) - k > 0 else np.nan,
            "exc": d.loc[v.index, "exc"].mean(), "yr": yr}


def _p(x, d=2):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}%"


def table(title: str, d: pd.DataFrame, col: str, years) -> list[str]:
    L = [f"### {title}", "",
         "| 熱度 | 筆數 | 平均 | 中位數 | 勝率 | 刪前 5% 最賺 | 同月超額 | " + " | ".join(str(y) for y in years) + " |",
         "|---|---:|---:|---:|---:|---:|---:|" + "---:|" * len(years)]
    for lab in ["全部"] + LABELS:
        s = stats(d if lab == "全部" else d[d["heat"] == lab], col)
        if not s["n"]:
            L.append(f"| {lab} | 0 |" + " |" * (5 + len(years)))
            continue
        ys = " | ".join(_p(s["yr"].get(y, np.nan), 1) if (d[(d["year"] == y) & (True if lab == "全部" else d["heat"] == lab)][col]
                                                             .notna().sum() >= 5) else "—" for y in years)
        L.append(f"| {lab} | {s['n']} | {_p(s['mean'])} | {_p(s['median'])} | {s['win']:.0%} | {_p(s['drop5'])} | "
                 f"{_p(s['exc'])} | {ys} |")
    hot, oth = d[d["heat"] == "熱門"], d[d["heat"] != "熱門"]
    beat = sum(1 for y in years if hot[hot["year"] == y][col].notna().sum() >= 5
               and hot[hot["year"] == y][col].mean() > oth[oth["year"] == y][col].mean())
    cnt = sum(1 for y in years if hot[hot["year"] == y][col].notna().sum() >= 5)
    L += ["", f"熱門勝過非熱門的年數：{beat}／{cnt}（年度筆數 ≥ 5 才計）", ""]
    return L


def quintiles(d: pd.DataFrame, col: str, name: str) -> list[str]:
    L = [f"| {name} 分組 | 範圍 | 筆數 | 平均 | 同月超額 |", "|---|---|---:|---:|---:|"]
    for f, fname in (("heat_a", "熱度 A"), ("heat_b_vw", "熱度 B"), ("heat_c_n", "熱度 C")):
        x = d[[f, col, "exc"]].dropna()
        if len(x) < 50:
            continue
        q = pd.qcut(x[f], 5, labels=False, duplicates="drop")
        for k, g in x.groupby(q):
            L.append(f"| {fname} Q{int(k) + 1} | {g[f].min():.2f}～{g[f].max():.2f} | {len(g)} | {_p(g[col].mean())} | "
                     f"{_p(g['exc'].mean())} |")
    return L + [""]


def report(ev: pd.DataFrame, r: pd.DataFrame) -> str:
    years = sorted(ev["year"].unique())
    ev["exc_h20"] = ev["h20"] - with_excess(ev, "h20")
    ev["exc_sl"] = ev["sl10tp20"] - with_excess(ev, "sl10tp20")
    r["exc_lim"] = r["lim_h30"] - with_excess(r, "lim_h30")
    r1 = ev[(ev["pos252_t"] > 80) & (ev["dev_ema20_t"] > 5) & (ev["dev_ema20_t"] <= 10) & (ev["ema20_slope5_t"] > 2)
            & (ev["gap_t1"] <= 0)].assign(exc=lambda x: x["exc_sl"])
    r2a = r[(r["mkt_ret20_tm1"] <= -5) & (r["ema20_slope5_t"] <= -2)].assign(exc=lambda x: x["exc_lim"])
    r2b = r[(r["mkt_regime_tm1"] == "bear") & (r["dev_ema20_t"] <= -5)].assign(exc=lambda x: x["exc_lim"])
    allev = ev.assign(exc=ev["exc_h20"])
    share = ev["heat"].value_counts(normalize=True)
    L = ["# 族群熱度與績效（2017–2026 歷史資料）", "",
         "> 問題：訊號股票所屬的產業當時是否「熱門」，績效會不會比較好？",
         "> 熱門＝產業資金集中度（熱度 A）≥ 1.5 倍平常，且產業近 20 日漲幅勝過大盤（熱度 B > 0）；"
         "冷門＝A < 0.8 且 B < 0；其餘為普通。門檻在看結果前就固定。熱度一律用訊號前一個交易日的值。",
         "> 報酬一律保守成本（全額手續費＋證交稅＋一檔滑價）。「同月超額」＝該筆報酬減去同月份全部爆量事件的平均，"
         "扣掉大盤好壞的影響；正數代表比同時期其他爆量股好。", "",
         f"全部爆量事件中：熱門 {share.get('熱門', 0):.0%}、普通 {share.get('普通', 0):.0%}、"
         f"冷門 {share.get('冷門', 0):.0%}、未知 {share.get('未知', 0):.0%}（產業有效家數 < 5 或資料不足）。", "",
         "## 一、影子規則", ""]
    L += table("R1C1（停損 −10%／停利 +20%）", r1, "sl10tp20", years)
    L += table("R2A（T 收盤限價、持有 30 日）", r2a, "lim_h30", years)
    L += table("R2B（T 收盤限價、持有 30 日）", r2b, "lim_h30", years)
    L += ["## 二、全部爆量事件與各型態（隔日開盤進場、持有 20 日）", ""]
    L += table("全部爆量事件", allev, "h20", years)
    for k, name in PATTERNS.items():
        if k in ev:
            L += table(f"型態：{name}", allev[allev[k].astype(bool)], "h20", years)
    L += ["## 三、單一熱度五分組（全部爆量事件，持有 20 日）", ""] + quintiles(allev, "h20", "全部事件")
    L += ["R1C1：", ""] + quintiles(r1, "sl10tp20", "R1C1")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--r2", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ev, r = load(Path(a.build), Path(a.r2))
    Path(a.out).write_text(report(ev, r), encoding="utf-8")
    print(f"寫入 {a.out}")


if __name__ == "__main__":
    main()
