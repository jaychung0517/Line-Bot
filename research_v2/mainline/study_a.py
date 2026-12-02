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
MIN_YEARS = 4        # 訓練期至少 4 個年份各有 ≥10 筆，正報酬年比例才有意義
MIN_VALID_N = 30     # 驗證期至少 30 筆才算有效驗證
CONTROL_PER_EXIT = 150  # 對照組：每種出場各抽訓練期未入選的組合（依出場分層，避免出場組成不同造成假差異）


def load_inputs(build: Path, all_events: bool = False) -> tuple[pd.DataFrame, np.ndarray]:
    """主要統計只用 first_in_20d；all_events=True 為敏感度版本（同股 20 日內重複事件也納入）。"""
    ev = pd.read_parquet(build / "events_features.parquet")
    keep = ~ev["censored"] & (ev["entry_status"] == "OK")
    if not all_events:
        keep &= ev["first_in_20d"]
    ev = ev[keep].reset_index(drop=True)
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
    if sub.shape[0] == 0:
        z = np.zeros(sub.shape[1], int)
        nan = np.full(sub.shape[1], np.nan)
        return {"n": z, "mean": nan, "drop5": nan, "pos_year_ratio": nan, "worst_year": nan, "years": z}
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
        res["enough_years"] = res["years"] >= MIN_YEARS
        cand = (res["k"] >= 2) & res["enough_years"]
        sel = res[cand & res["beats_null"] & res[f"pass_{min(GRID_POS)}_{min(GRID_WORST)}"]]
        ctl = res[cand & ~res.index.isin(sel.index)]
        ctl = ctl.sample(frac=1.0, random_state=0).groupby("exit_id").head(CONTROL_PER_EXIT)
        (out / "control_train.json").write_text(json.dumps(
            [{"combo": c, "exit_id": e} for c, e in zip(ctl["combo"], ctl["exit_id"])], ensure_ascii=False))
        res.to_parquet(out / "combos_train.parquet", index=False)
        thr.to_parquet(out / "null_train.parquet", index=False)
        base.to_parquet(out / "baseline_train.parquet", index=False)
        (out / "selected_train.json").write_text(json.dumps(
            [{"combo": c, "exit_id": e} for c, e in zip(sel["combo"], sel["exit_id"])], ensure_ascii=False))
        return res
    e, x = ev[period].reset_index(drop=True), net[period]
    yr, dates = e["year"].to_numpy(), e["date"].to_numpy()
    F = {name: dict(lv) for name, lv in _levels(e, factors, patterns)}

    def evaluate(items):
        by_combo, rows = {}, []
        for s_ in items:
            by_combo.setdefault(s_["combo"], []).append(s_["exit_id"])
        for combo, exits in by_combo.items():
            m = np.ones(len(e), bool)
            for part in combo.split(" & "):
                name, lvl = part.split("=", 1)
                m &= F.get(name, {}).get(lvl, np.zeros(len(e), bool))
            r = _rows(combo, combo.count("&") + 1, m, x[m], yr[m], dates[m])
            rows.append(r[r["exit_id"].isin(exits)])
        res_ = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["combo", "exit_id", "n"])
        if len(res_):
            res_["valid_pass"] = (res_["n"] >= MIN_VALID_N) & (res_["mean"] > 0) & (res_["drop5"] > 0)
        return res_

    res = evaluate(json.loads((out / "selected_train.json").read_text()))
    ctl_f = out / "control_train.json"
    if ctl_f.exists():
        evaluate(json.loads(ctl_f.read_text())).to_parquet(out / f"combos_{stage}_control.parquet", index=False)
    base = _rows("全部事件", 0, None, x, yr, dates)
    res.to_parquet(out / f"combos_{stage}.parquet", index=False)
    base.to_parquet(out / f"baseline_{stage}.parquet", index=False)
    return res


REP_EXITS = ["H5", "H20", "EMA10X", "TS3_EMA10X", "SL7_TPNONE", "SL10_TP20", "E1_EMA5", "RT2"]


def _f(x, d=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{d}f}"


def combo_mask(ev, combo, factors=FACTORS, patterns=PATTERNS):
    F = {name: dict(lv) for name, lv in _levels(ev, factors, patterns)}
    m = np.ones(len(ev), bool)
    for part in combo.split(" & "):
        name, lvl = part.split("=", 1)
        m &= F.get(name, {}).get(lvl, np.zeros(len(ev), bool))
    return m


def report(ev, net, out: Path, factors=FACTORS, patterns=PATTERNS) -> str:
    """方案 A 繁中報告（訓練＋驗證；保留期結果存在時一併列出）。"""
    from research_v2.mainline.metrics import summarize
    out = Path(out)
    tr = pd.read_parquet(out / "combos_train.parquet")
    L = ["# 主線 V2｜方案 A 規則組合研究報告", "",
         "> 逐筆淨報酬 %（主成本：手續費 0.1425%×2.8 折、證交稅 0.3%）；T+1 開盤進場；最長 40 交易日。"
         "母體為流動性、乾淨、暖機 252 根、20 日內首次、非右設限、可進場的爆量紅 K 事件。R 不參與任何彙總。", ""]
    n_tr, n_va = int(_period_mask(ev, "train").sum()), int(_period_mask(ev, "validate").sum())
    tested = int(len(tr[tr["k"] >= 2]))
    L += ["## 1. 樣本與測試規模", "",
          f"- 訓練期 2016–2022 事件（實際自 2017 年起：需 252 根暖機） {n_tr:,}；驗證期 2023–2024 事件 {n_va:,}；" + ("保留期 2025–2026 已執行一次。" if (out / "combos_holdout.parquet").exists() else "保留期 2025–2026 尚未開啟。"),
          f"- 2～4 因子組合 × 36 種出場，共測試 **{tested:,}** 個（組合, 出場）。隨機基準採第 99 百分位，"
          f"純運氣下仍預期約 {tested // 100:,} 個會「贏過隨機」，因此驗證期才是真正的篩選。", ""]
    for st in ("train", "validate", "holdout"):
        f = out / f"baseline_{st}.parquet"
        if not f.exists():
            continue
        b = pd.read_parquet(f)
        L += [f"## 2{'abc'['train validate holdout'.split().index(st)]}. 基準：全部事件（{st}）", "",
              "| 出場 | 筆數 | 平均 % | 刪前5%後 % | 正報酬年比例 | 最差年 % |", "|---|---:|---:|---:|---:|---:|"]
        for _, r in b.iterrows():
            L.append(f"| {r.exit_id} | {int(r.n):,} | {_f(r['mean'])} | {_f(r.drop5)} | {_f(r.pos_year_ratio)} | {_f(r.worst_year)} |")
        L.append("")
    one = tr[tr["k"] == 1]
    L += ["## 3. 單因子（訓練期）：刪前 5% 最賺後平均 %", "",
          "代表性出場；完整 36 種見 `combos_train.parquet`。", "",
          "| 因子=分段 | 筆數 | " + " | ".join(REP_EXITS) + " |", "|---|---:|" + "---:|" * len(REP_EXITS)]
    base = pd.read_parquet(out / "baseline_train.parquet").set_index("exit_id")
    L.append("| 全部事件 | " + f"{int(base.loc['H5', 'n']):,} | " + " | ".join(_f(base.loc[e, "drop5"]) for e in REP_EXITS) + " |")
    for combo, g in one.groupby("combo", sort=False):
        g = g.set_index("exit_id")
        L.append(f"| {combo} | {int(g.loc['H5', 'n']) if 'H5' in g.index else 0:,} | "
                 + " | ".join(_f(g.loc[e, "drop5"]) if e in g.index else "—" for e in REP_EXITS) + " |")
    L += ["", "## 4. 訓練期門檻網格（2～4 因子、贏過隨機基準 p99、≥4 個年份各 ≥10 筆）", "",
          "| 正報酬年比例 ≥ | 最差年 ≥ 0% | ≥ −1% | ≥ −2% |", "|---|---:|---:|---:|"]
    multi = tr[(tr["k"] >= 2) & tr["beats_null"] & tr["enough_years"]]
    for p_ in GRID_POS:
        L.append(f"| {p_:.0%} | " + " | ".join(f"{int(multi[f'pass_{p_}_{w}'].sum()):,}" for w in GRID_WORST) + " |")
    va_f = out / "combos_validate.parquet"
    if va_f.exists():
        va = pd.read_parquet(va_f)
        m = tr.merge(va, on=["combo", "exit_id"], suffixes=("_tr", "_va"))
        ok = m[m["valid_pass"]]
        enough = m[m["n_va"] >= MIN_VALID_N]
        ctl_f = out / "combos_validate_control.parquet"
        ctl_line = ""
        if ctl_f.exists():
            c = pd.read_parquet(ctl_f)
            ce = c[c["n"] >= MIN_VALID_N]
            ctl_line = (f"- **對照組**（訓練期未入選、隨機抽 {len(c):,} 個）：驗證期 n ≥ {MIN_VALID_N} 的 {len(ce):,} 個中，"
                        f"通過同樣標準者 {int(ce['valid_pass'].sum()):,}（{ce['valid_pass'].mean():.1%}）。"
                        "入選組的通過率若沒有明顯高於對照組，代表訓練期的篩選沒有預測力。")
        L += ["", "## 5. 驗證期 2023–2024", "",
              f"- 訓練期入選 {len(m):,} 個（組合, 出場）（需 ≥{MIN_YEARS} 個年份各 ≥10 筆、贏過隨機 p99、最寬門檻）；"
              f"驗證期 n ≥ {MIN_VALID_N} 的有 {len(enough):,} 個，其中「平均 > 0 且刪前 5% 後 > 0」**{len(ok):,}**"
              f"（{len(ok) / max(len(enough), 1):.1%}）。", ctl_line, "",
              f"依驗證期刪前 5% 後平均排序前 30（驗證 n ≥ {MIN_VALID_N}；同一組合只列最佳出場）：", "",
              "| 組合 | 出場 | 訓練 n | 訓練 刪5% | 訓練 正年比 | 訓練 最差年 | 驗證 n | 驗證 平均 | 驗證 刪5% |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
        top = ok.sort_values("drop5_va", ascending=False).drop_duplicates("combo").head(30)
        for _, r in top.iterrows():
            L.append(f"| {r.combo} | {r.exit_id} | {int(r.n_tr):,} | {_f(r.drop5_tr)} | {_f(r.pos_year_ratio_tr)} | "
                     f"{_f(r.worst_year_tr)} | {int(r.n_va):,} | {_f(r.mean_va)} | {_f(r.drop5_va)} |")
        # 前 10 名的完整指標（訓練＋驗證合併、日期群集信賴區間）
        L += ["", "### 前 10 名完整指標（2016–2024 合併）", "",
              "| 組合 | 出場 | n | 平均 | 中位數 | 勝率 | 獲利因子 | 刪5% | 刪10% | 兩端截尾 | 正年比 | 最差年 | 月度最大回落 | 95% CI | 最大年占比 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|"]
        per = _period_mask(ev, "train") | _period_mask(ev, "validate")
        for _, r in top.head(10).iterrows():
            mk = combo_mask(ev, r.combo, factors, patterns) & per
            j = EXIT_IDS.index(r.exit_id)
            v = net[mk, j]
            sub = ev.loc[mk, ["date", "year", "code"]].assign(net_pct=v, days=0)
            sub = sub[np.isfinite(v)]
            sm = summarize(sub, ci=True)
            lo, hi = sm["ci95_date_cluster"]
            L.append(f"| {r.combo} | {r.exit_id} | {sm['n']:,} | {_f(sm['mean'])} | {_f(sm['median'])} | "
                     f"{sm['win_rate']:.0%} | {_f(sm['profit_factor'])} | {_f(sm['mean_drop_top5'])} | "
                     f"{_f(sm['mean_drop_top10'])} | {_f(sm['trim5_both'])} | {_f(sm['pos_year_ratio'])} | "
                     f"{_f(sm['worst_year_mean'])} | {_f(sm['monthly_max_dd'])} | [{_f(lo)}, {_f(hi)}] | "
                     f"{_f(sm['top_year_share'])} |")
    ho_f = out / "combos_holdout.parquet"
    if va_f.exists() and ho_f.exists():
        ho = pd.read_parquet(ho_f)
        mm = m.merge(ho[["combo", "exit_id", "n", "mean", "drop5", "valid_pass"]].rename(
            columns={"n": "n_ho", "mean": "mean_ho", "drop5": "drop5_ho", "valid_pass": "pass_ho"}), on=["combo", "exit_id"])
        V = mm[mm["valid_pass"]]
        NV = mm[~mm["valid_pass"] & (mm["n_va"] >= MIN_VALID_N)]
        rate = lambda d: (f"{int(d.loc[d['n_ho'] >= MIN_VALID_N, 'pass_ho'].sum()):,}／{int((d['n_ho'] >= MIN_VALID_N).sum()):,}"
                          f"（{d.loc[d['n_ho'] >= MIN_VALID_N, 'pass_ho'].mean():.1%}）") if (d["n_ho"] >= MIN_VALID_N).any() else "—"
        L += ["", "## 6. 保留期 2025–2026（只執行一次）", "",
              f"通過標準同驗證期：保留期 n ≥ {MIN_VALID_N}、平均 > 0、刪前 5% 最賺後 > 0。", "",
              "| 組別 | 保留期通過／有效（n ≥ 30） |", "|---|---:|",
              f"| 驗證通過組（訓練入選且驗證通過） | {rate(V)} |",
              f"| 訓練入選但驗證未通過 | {rate(NV)} |"]
        hc_f = out / "combos_holdout_control.parquet"
        if hc_f.exists():
            hc = pd.read_parquet(hc_f).rename(columns={"n": "n_ho", "valid_pass": "pass_ho"})
            L.append(f"| 對照組（訓練未入選） | {rate(hc)} |")
        L += ["", "### 驗證通過組：依出場方式的保留期通過率", "", "| 出場 | 驗證通過組合數 | 保留期通過／有效 | 保留期平均（中位數）% |",
              "|---|---:|---:|---:|"]
        for ex, g in V.groupby("exit_id"):
            gg = g[g["n_ho"] >= MIN_VALID_N]
            L.append(f"| {ex} | {len(g):,} | {rate(g)} | {_f(gg['mean_ho'].median()) if len(gg) else '—'} |")
        L += ["", "### 第 5 節前 30 名在保留期的表現", "",
              "| 組合 | 出場 | 驗證 刪5% | 保留 n | 保留 平均 | 保留 刪5% | 保留通過 |", "|---|---|---:|---:|---:|---:|---|"]
        t30 = top[["combo", "exit_id", "drop5_va"]].merge(
            ho[["combo", "exit_id", "n", "mean", "drop5", "valid_pass"]], on=["combo", "exit_id"], how="left")
        for _, r in t30.iterrows():
            L.append(f"| {r.combo} | {r.exit_id} | {_f(r.drop5_va)} | {int(r.n) if pd.notna(r.n) else 0:,} | "
                     f"{_f(r['mean'])} | {_f(r.drop5)} | {'✔' if bool(r.valid_pass) else '✘'} |")
    strat = []
    for st, label in (("validate", "驗證期 2023–2024"), ("holdout", "保留期 2025–2026")):
        sf, cf = out / f"combos_{st}.parquet", out / f"combos_{st}_control.parquet"
        if not (sf.exists() and cf.exists()):
            continue
        sel_df = pd.read_parquet(sf)
        if st == "holdout" and (out / "combos_validate.parquet").exists():
            vp = pd.read_parquet(out / "combos_validate.parquet")[["combo", "exit_id", "valid_pass"]].rename(
                columns={"valid_pass": "vpass"})
            sel_df = sel_df.merge(vp, on=["combo", "exit_id"])
            sel_df = sel_df[sel_df["vpass"]]
        ctl_df = pd.read_parquet(cf)
        a = sel_df[sel_df["n"] >= MIN_VALID_N].groupby("exit_id")["valid_pass"].agg(["size", "mean"])
        b = ctl_df[ctl_df["n"] >= MIN_VALID_N].groupby("exit_id")["valid_pass"].agg(["size", "mean"])
        j = a.join(b, lsuffix="_sel", rsuffix="_ctl", how="inner")
        if not len(j):
            continue
        w = j["size_sel"] / j["size_sel"].sum()
        sel_rate, ctl_adj = float((w * j["mean_sel"]).sum()), float((w * j["mean_ctl"]).sum())
        strat += ["", f"### {label}：入選組 vs 對照組（依出場分層）", "",
                  f"同一種出場內比較，再依入選組的出場組成加權：入選組 **{sel_rate:.1%}**，"
                  f"出場組成相同的對照組 **{ctl_adj:.1%}**，差距 {sel_rate - ctl_adj:+.1%}。", "",
                  "| 出場 | 入選組 有效數 | 入選組 通過率 | 對照組 有效數 | 對照組 通過率 |", "|---|---:|---:|---:|---:|"]
        for ex, r in j.sort_values("size_sel", ascending=False).iterrows():
            strat.append(f"| {ex} | {int(r.size_sel):,} | {r.mean_sel:.1%} | {int(r.size_ctl):,} | {r.mean_ctl:.1%} |")
    if strat:
        L += ["", "## 7. 依出場分層的入選組 vs 對照組",
              "", "不同出場方式本身的通過率差異很大（短線出場幾乎全部失敗）。為了只看「條件篩選」的效果，"
              "在同一種出場內比較入選組與對照組。保留期的入選組只計入驗證也通過者。"] + strat
    L += ["", "## 已知限制", "",
          "- 存活者偏誤：2016 年後下市普通股約 46 檔無行情。產業分類為現行歸屬。",
          "- 只驗證盤後訊號、隔日開盤進場；無盤中資料。個股開高低量只做內部一致性檢查。",
          "- E 系列沿用 V1.3 引擎（含第 3 日進展檢查、需前波高點才可用 E1～E3）。",
          "- 組合之間高度重疊（同一批事件在不同組合重複出現），入選數量不代表獨立的策略數。", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", required=True, choices=list(PERIODS) + ["report"])
    ap.add_argument("--confirm-holdout", action="store_true")
    ap.add_argument("--all-events", action="store_true", help="敏感度：納入 20 日內重複事件")
    a = ap.parse_args()
    if a.stage == "holdout" and not a.confirm_holdout:
        raise SystemExit("保留期只能在使用者同意後執行一次：加 --confirm-holdout")
    ev, net = load_inputs(Path(a.build), a.all_events)
    if a.stage == "report":
        txt = report(ev, net, Path(a.out))
        (Path(a.out) / "report_a.md").write_text(txt)
        print(txt[:3000])
        return
    res = run_stage(ev, net, a.stage, Path(a.out))
    print(a.stage, "rows", len(res))


if __name__ == "__main__":
    main()
