"""主線 V2 第二輪：逐年滾動選規則（規格 2026-12-02-mainline-round2-swing-design §3、§8）。

每個檢驗年 Y：只用「Y 第一個交易日往前 60 個交易日」之前的事件，在 2～3 因子組合 × (進場 × 波段出場) 中
以保守成本挑規則，再看這些規則在 Y 年的表現（主成本與保守成本）；同年另抽「訓練未入選」對照組（每欄 150 個）。
規則鍵 = 組合 | 進場 | 出場。
用法
  python -m research_v2.mainline.study_r2 --build R2_BUILD_DIR --out OUT_DIR
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.exits import SWING_IDS
from research_v2.mainline.study_a import FACTORS, PATTERNS, _levels, screen

FACTORS_R2 = {**FACTORS, "大盤20日漲幅": "mkt_ret20_tm1_b", "K棒實體": "avg_body10_b", "波動度": "atr_pct14_b",
              "量能趨勢": "vma_20_60_b", "5日漲幅": "ret_5_b"}
ENTRIES = ("OPEN", "LIMIT_TC")
COLS = [f"{e}|{x}" for e in ENTRIES for x in SWING_IDS]
YEARS = range(2020, 2027)
EMBARGO = 60
MIN_N, MIN_DATES, MIN_YEARS, POS_YEARS, WORST = 100, 30, 4, 0.6, -2.0
NULL_SIZES = [100, 150, 200, 300, 500, 1000, 2000, 5000]
CONTROL_PER_COL = 150


def stack(nets: dict, cost: str) -> np.ndarray:
    """nets[(entry, cost)] 為 n × 11（SWING_IDS 順序）；回傳 n × 22（COLS 順序）。"""
    return np.hstack([nets[(e, cost)] for e in ENTRIES])


def fold_train_mask(dates: pd.Series, year: int, embargo: int = EMBARGO) -> np.ndarray:
    cal = np.array(sorted(dates.unique()))
    first = int(np.searchsorted(cal, f"{year}-01-01"))
    cut = cal[max(first - embargo, 0)]
    return (dates < cut).to_numpy()


def block_null(net_col: np.ndarray, months: np.ndarray, sizes=NULL_SIZES, reps=300, q=99, seed=0) -> dict:
    """以月為區塊抽樣（保留同月群集），累積到 ≥ size 筆；回傳 {size: 刪前 5% 後平均的第 q 百分位}。"""
    ok = np.isfinite(net_col)
    v, m = net_col[ok], months[ok]
    if len(v) == 0:
        return {}
    order = np.argsort(m, kind="stable")
    v, m = v[order], m[order]
    _, starts, counts = np.unique(m, return_index=True, return_counts=True)
    rng = np.random.default_rng(seed)
    out = {}
    for size in sizes:
        if size > len(v):
            break
        res = []
        for _ in range(reps):
            picks, tot = [], 0
            while tot < size:
                b = rng.integers(len(starts))
                picks.append(v[starts[b]:starts[b] + counts[b]])
                tot += counts[b]
            x = np.concatenate(picks)
            k = int(np.ceil(len(x) * 0.05))
            res.append(np.sort(x)[: len(x) - k].mean())
        out[size] = float(np.percentile(res, q))
    return out


def _enum(e, x, factors, patterns, max_k=3):
    """訓練期 2～max_k 因子組合；回傳 DataFrame（combo, col, n, n_dates, drop5, pos_year_ratio, worst_year, years）。"""
    yr, dates = e["year"].to_numpy(), e["date"].to_numpy()
    F = _levels(e, factors, patterns)
    out = []

    def dfs(fi, mask, combo):
        for j in range(fi, len(F)):
            name, lv = F[j]
            for lvl, lm in lv:
                m2 = lm if mask is None else mask & lm
                if m2.sum() < MIN_N:
                    continue
                c2 = combo + [f"{name}={lvl}"]
                if len(c2) >= 2 and len(np.unique(dates[m2])) >= MIN_DATES:
                    sc = screen(x[m2], yr[m2])
                    out.append(pd.DataFrame({"combo": " & ".join(c2), "col": COLS, **sc}))
                if len(c2) < max_k:
                    dfs(j + 1, m2, c2)

    dfs(0, None, [])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["combo", "col", "n"])


def _mask(e, combo, F):
    m = np.ones(len(e), bool)
    for part in combo.split(" & "):
        name, lvl = part.split("=", 1)
        m &= F.get(name, {}).get(lvl, np.zeros(len(e), bool))
    return m


def _eval(e, xm, xc, items, F):
    """items：[(combo, col)]；回傳在 e（某年事件）中的表現（主、保守成本）。"""
    rows = []
    yr = e["year"].to_numpy()
    for combo, cols in pd.DataFrame(items, columns=["combo", "col"]).groupby("combo")["col"]:
        m = _mask(e, combo, F)
        idx = [COLS.index(c) for c in cols]
        sm, sc = screen(xm[m][:, idx], yr[m]), screen(xc[m][:, idx], yr[m])
        for t, c in enumerate(cols):
            rows.append({"combo": combo, "col": c, "rule": f"{combo} | {c}", "n": int(sc["n"][t]),
                         "mean_main": sm["mean"][t], "mean_cons": sc["mean"][t],
                         "drop5_main": sm["drop5"][t], "drop5_cons": sc["drop5"][t]})
    return pd.DataFrame(rows)


def run(ev: pd.DataFrame, nets: dict, out: Path, factors=FACTORS_R2, patterns=PATTERNS, years=YEARS, reps=300,
        log=print):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    xm, xc = stack(nets, "main"), stack(nets, "cons")
    months = ev["date"].str[:7].to_numpy()
    folds, oos, ctl = [], [], []
    for Y in years:
        tr = fold_train_mask(ev["date"], Y)
        te = ev["year"].astype(str).eq(str(Y)).to_numpy()
        e_tr = ev[tr].reset_index(drop=True)
        cand = _enum(e_tr, xc[tr], factors, patterns)
        sel = cand.iloc[0:0]
        if len(cand):
            thr = {c: block_null(xc[tr][:, k], months[tr], reps=reps, seed=k) for k, c in enumerate(COLS)}
            sizes = {c: np.array(sorted(t)) for c, t in thr.items()}

            def null_of(c, n):
                s = sizes[c]
                if not len(s):
                    return np.inf
                return thr[c][s[max(np.searchsorted(s, n, side="right") - 1, 0)]]

            cand["null_thr"] = [null_of(c, n) for c, n in zip(cand["col"], cand["n"])]
            ok = ((cand["n"] >= MIN_N) & (cand["years"] >= MIN_YEARS) & (cand["drop5"] > 0)
                  & (cand["drop5"] > cand["null_thr"]) & (cand["pos_year_ratio"] >= POS_YEARS)
                  & (cand["worst_year"] >= WORST))
            sel = cand[ok]
            rest = cand[~ok & (cand["n"] >= MIN_N)]
            rest = rest.sample(frac=1.0, random_state=Y).groupby("col").head(CONTROL_PER_COL)
        else:
            rest = cand
        e_te = ev[te].reset_index(drop=True)
        F_te = {name: dict(lv) for name, lv in _levels(e_te, factors, patterns)}
        if len(sel):
            o = _eval(e_te, xm[te], xc[te], list(zip(sel["combo"], sel["col"])), F_te)
            o = o.merge(sel[["combo", "col", "n", "drop5", "pos_year_ratio", "worst_year"]].rename(
                columns={"n": "n_train", "drop5": "drop5_train", "pos_year_ratio": "pos_train",
                         "worst_year": "worst_train"}), on=["combo", "col"])
            o["year"] = Y
            oos.append(o)
        if len(rest):
            c = _eval(e_te, xm[te], xc[te], list(zip(rest["combo"], rest["col"])), F_te)
            c["year"] = Y
            ctl.append(c)
        folds.append({"year": Y, "train_events": int(tr.sum()), "test_events": int(te.sum()),
                      "n_candidates": int(len(cand)), "n_selected": int(len(sel)),
                      "train_last_date": str(ev.loc[tr, "date"].max()) if tr.any() else None})
        log(f"{Y}: 訓練 {int(tr.sum()):,} 事件、候選 {len(cand):,}、入選 {len(sel):,}")
    folds = pd.DataFrame(folds)
    oos = pd.concat(oos, ignore_index=True) if oos else pd.DataFrame(columns=["year", "rule", "n"])
    ctl = pd.concat(ctl, ignore_index=True) if ctl else pd.DataFrame(columns=["year", "rule", "n"])
    folds.to_parquet(out / "r2_folds.parquet", index=False)
    oos.to_parquet(out / "r2_oos.parquet", index=False)
    ctl.to_parquet(out / "r2_control.parquet", index=False)
    return folds, oos, ctl


def load(build: Path):
    ev = pd.read_parquet(build / "events_r2.parquet")
    ev = ev[ev["first_in_20d"] & ~ev["censored60"]].reset_index(drop=True)
    tr = pd.read_parquet(build / "trades_r2.parquet",
                         columns=["ev_id", "entry", "cost", "exit_id", "status", "net_pct"])
    tr = tr[tr["status"] == "OK"]
    nets = {}
    for (entry, cost), g in tr.groupby(["entry", "cost"]):
        w = g.pivot(index="ev_id", columns="exit_id", values="net_pct").reindex(index=ev["ev_id"], columns=SWING_IDS)
        nets[(entry, cost)] = w.to_numpy(float)
    return ev, nets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ev, nets = load(Path(a.build))
    folds, oos, ctl = run(ev, nets, Path(a.out))
    print(folds.to_string())
    (Path(a.out) / "r2_frozen_settings.json").write_text(json.dumps(
        {"factors": FACTORS_R2, "cols": COLS, "years": list(YEARS), "embargo": EMBARGO, "min_n": MIN_N,
         "min_dates": MIN_DATES, "min_years": MIN_YEARS, "pos_years": POS_YEARS, "worst": WORST,
         "null": "month-block, per column valid trades, p99", "cost_for_selection": "cons"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
