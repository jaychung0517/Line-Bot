"""主線 V2 方案 A：規則組合研究（規格 §6）。

期間：訓練 2016–2022、驗證 2023–2024、保留 2025–2026（保留期需 --confirm-holdout，只跑一次）。
母體：events_features 中 first_in_20d、非 censored、entry_status=OK 的事件；主成本情境。
組合：每個因子取一個分段，2～4 因子；「型態」為一個因子，分段為 9 個型態旗標（可重疊）。
篩選（訓練期）：n ≥ 100、交易日 ≥ 30、刪前 5% 最賺後平均 > 0 且高於隨機基準第 99 百分位、
             正報酬年份比例 ≥ 0.6、最差年平均 ≥ −2%（最寬門檻；報告另列 3×3 門檻網格）。
用法
  python -m research_v2.mainline.study_a --build BUILD_DIR --out OUT_DIR --stage train|validate|holdout
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.exits import EXIT_IDS

PERIODS = {"train": ("2016", "2022"), "validate": ("2023", "2024"), "holdout": ("2025", "2026")}
FACTORS = {"爆量倍率": "ratio_bucket", "252日位階": "pos252_t_b", "EMA20乖離": "dev_ema20_t_b",
           "EMA20斜率": "ema20_slope5_t_b", "大盤狀態": "mkt_regime_tm1", "大盤乖離": "mkt_dev_ema20_tm1_b",
           "熱度A": "heat_a_b", "熱度B": "heat_b_b", "熱度C": "heat_c_b", "跳空": "gap_t1_b"}
PATTERNS = ["low_base", "spring_reclaim", "bullish_fvg", "prior_20d_breakout", "prior_52w_breakout",
            "breakout_momentum", "support_resistance_flip", "ath", "pattern_none"]
SKIP_LEVELS = {"NA", "UNKNOWN"}
GRID_POS = (0.6, 0.7, 0.8)
GRID_WORST = (0.0, -1.0, -2.0)
NULL_SIZES = [100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000, 20000]
MIN_YEAR_N = 10


def load_inputs(build: Path) -> tuple[pd.DataFrame, np.ndarray]:
    ev = pd.read_parquet(build / "events_features.parquet")
    ev = ev[ev["first_in_20d"] & ~ev["censored"] & (ev["entry_status"] == "OK")].reset_index(drop=True)
    tr = pd.read_parquet(build / "trades.parquet", columns=["ev_id", "cost", "exit_id", "status", "net_pct"])
    tr = tr[(tr["cost"] == "main") & (tr["status"] == "OK")]
    w = tr.pivot(index="ev_id", columns="exit_id", values="net_pct").reindex(index=ev["ev_id"], columns=EXIT_IDS)
    return ev, w.to_numpy(float)


def _levels(ev, factors, patterns):
    out = []
    pats = [(p, ev[p].to_numpy(bool)) for p in patterns if p in ev]
    if pats:
        out.append(("型態", pats))
    for name, col in factors.items():
        if col not in ev:
            continue
        lv = [(l, (ev[col] == l).to_numpy()) for l in sorted(ev[col].astype(str).unique()) if l not in SKIP_LEVELS]
        out.append((name, lv))
    return out


def screen(sub: np.ndarray, yr: np.ndarray) -> dict:
    """sub：m×E 淨報酬 %（NaN = 該出場無交易）；回傳每個出場的篩選指標陣列。"""
    valid = ~np.isnan(sub)
    n = valid.sum(0)
    s = np.where(valid, sub, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s.sum(0) / n
        srt = np.sort(sub, axis=0)
        cs = np.nancumsum(srt, axis=0)
        k = n - np.floor(n * 0.05).astype(int)
        drop5 = np.where(k > 0, cs[np.clip(k - 1, 0, None), np.arange(sub.shape[1])] / np.maximum(k, 1), np.nan)
        ys = []
        for y in np.unique(yr):
            r = yr == y
            ny = valid[r].sum(0)
            ys.append(np.where(ny >= MIN_YEAR_N, s[r].sum(0) / np.maximum(ny, 1), np.nan))
        ys = np.array(ys)
        cnt = (~np.isnan(ys)).sum(0)
        pos = np.where(cnt > 0, (ys > 0).sum(0) / np.maximum(cnt, 1), np.nan)
        worst = np.where(cnt > 0, np.nanmin(np.where(np.isnan(ys), np.inf, ys), axis=0), np.nan)
    return {"n": n, "mean": mean, "drop5": drop5, "pos_year_ratio": pos, "worst_year": worst, "years": cnt}


def _rows(combo, k, m, sub, yr, dates):
    sc = screen(sub, yr)
    nd = len(np.unique(dates))
    return pd.DataFrame({"combo": combo, "k": k, "exit_id": EXIT_IDS, "n_dates": nd, **sc})


def enumerate_combos(ev, net, period, factors=FACTORS, patterns=PATTERNS, min_n=100, min_dates=30,
                     max_k=4) -> pd.DataFrame:
    e, x = ev[period].reset_index(drop=True), net[period]
    yr, dates = e["year"].to_numpy(), e["date"].to_numpy()
    F = _levels(e, factors, patterns)
    out = []

    def dfs(fi, mask, combo):
        for j in range(fi, len(F)):
            name, lv = F[j]
            for lvl, lm in lv:
                m2 = lm if mask is None else mask & lm
                if m2.sum() < min_n:
                    continue
                c2 = combo + [f"{name}={lvl}"]
                if len(np.unique(dates[m2])) >= min_dates:
                    out.append(_rows(" & ".join(c2), len(c2), m2, x[m2], yr[m2], dates[m2]))
                if len(c2) < max_k:
                    dfs(j + 1, m2, c2)

    dfs(0, None, [])
    if not out:
        return pd.DataFrame(columns=["combo", "k", "exit_id", "n_dates", "n", "mean", "drop5"])
    res = pd.concat(out, ignore_index=True)
    return res[res["n"] >= min_n].reset_index(drop=True)


def null_thresholds(net, period, sizes=NULL_SIZES, reps=1000, q=99, seed=0) -> pd.DataFrame:
    """從期間事件隨機抽同樣筆數，刪前 5% 最賺後平均的第 q 百分位。"""
    x = net[period]
    rng = np.random.default_rng(seed)
    rows = []
    for size in sizes:
        if size > len(x):
            break
        d = np.array([screen(x[rng.choice(len(x), size, replace=False)], np.zeros(size))["drop5"]
                      for _ in range(reps)])
        thr = np.nanpercentile(d, q, axis=0)
        rows += [{"size": size, "exit_id": e, "thr": t} for e, t in zip(EXIT_IDS, thr)]
    return pd.DataFrame(rows)


def _attach_thr(res, thr):
    sizes = np.array(sorted(thr["size"].unique()))
    t = thr.set_index(["size", "exit_id"])["thr"]
    s = sizes[np.clip(np.searchsorted(sizes, res["n"].to_numpy(), side="right") - 1, 0, None)]
    res = res.copy()
    res["null_thr"] = [t.get((a, b), np.nan) for a, b in zip(s, res["exit_id"])]
    return res


def _period_mask(ev, stage):
    a, b = PERIODS[stage]
    y = ev["year"].astype(str)
    return ((y >= a) & (y <= b)).to_numpy()


def run_stage(ev, net, stage, out: Path, factors=FACTORS, patterns=PATTERNS, null_reps=1000,
              min_n=100, min_dates=30) -> pd.DataFrame:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    period = _period_mask(ev, stage)
    if stage == "train":
        res = enumerate_combos(ev, net, period, factors, patterns, min_n, min_dates)
        thr = null_thresholds(net, period, reps=null_reps)
        res = _attach_thr(res, thr)
        base = _rows("全部事件", 0, None, net[period], ev.loc[period, "year"].to_numpy(),
                     ev.loc[period, "date"].to_numpy())
        res["beats_null"] = res["drop5"] > res["null_thr"]
        for p in GRID_POS:
            for w in GRID_WORST:
                res[f"pass_{p}_{w}"] = (res["drop5"] > 0) & (res["pos_year_ratio"] >= p) & (res["worst_year"] >= w)
        sel = res[(res["k"] >= 2) & res["beats_null"] & res[f"pass_{min(GRID_POS)}_{min(GRID_WORST)}"]]
        res.to_parquet(out / "combos_train.parquet", index=False)
        thr.to_parquet(out / "null_train.parquet", index=False)
        base.to_parquet(out / "baseline_train.parquet", index=False)
        (out / "selected_train.json").write_text(json.dumps(
            [{"combo": c, "exit_id": e} for c, e in zip(sel["combo"], sel["exit_id"])], ensure_ascii=False))
        return res
    sel = json.loads((out / "selected_train.json").read_text())
    e, x = ev[period].reset_index(drop=True), net[period]
    yr, dates = e["year"].to_numpy(), e["date"].to_numpy()
    F = {name: dict(lv) for name, lv in _levels(e, factors, patterns)}
    rows = []
    by_combo = {}
    for s in sel:
        by_combo.setdefault(s["combo"], []).append(s["exit_id"])
    for combo, exits in by_combo.items():
        m = np.ones(len(e), bool)
        for part in combo.split(" & "):
            name, lvl = part.split("=", 1)
            m &= F.get(name, {}).get(lvl, np.zeros(len(e), bool))
        r = _rows(combo, combo.count("&") + 1, m, x[m], yr[m], dates[m])
        rows.append(r[r["exit_id"].isin(exits)])
    res = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["combo", "exit_id"])
    base = _rows("全部事件", 0, None, x, yr, dates)
    res.to_parquet(out / f"combos_{stage}.parquet", index=False)
    base.to_parquet(out / f"baseline_{stage}.parquet", index=False)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", required=True, choices=list(PERIODS))
    ap.add_argument("--confirm-holdout", action="store_true")
    a = ap.parse_args()
    if a.stage == "holdout" and not a.confirm_holdout:
        raise SystemExit("保留期只能在使用者同意後執行一次：加 --confirm-holdout")
    ev, net = load_inputs(Path(a.build))
    res = run_stage(ev, net, a.stage, Path(a.out))
    print(a.stage, "rows", len(res))


if __name__ == "__main__":
    main()
