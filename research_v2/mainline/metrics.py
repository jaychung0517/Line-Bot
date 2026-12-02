"""主線 V2：逐筆淨報酬 % 的績效與穩定性指標（規格 §5）。R 不出現在這裡。"""
import numpy as np
import pandas as pd

MIN_YEAR_N = 10  # 筆數少於此的年份不列入正報酬年份比例與最差年


def _drop_top(v: np.ndarray, p: float) -> float:
    k = int(np.ceil(len(v) * p))  # 無條件進位：小樣本至少刪 1 筆
    return float(np.sort(v)[: len(v) - k].mean()) if len(v) - k > 0 else np.nan


def summarize(t: pd.DataFrame, ci: bool = False, seed: int = 0, reps: int = 1000) -> dict:
    """t 需含 net_pct、date、year、code、days。"""
    v = t["net_pct"].to_numpy(float)
    n = len(v)
    if n == 0:
        return {"n": 0}
    pos, neg = v[v > 0].sum(), -v[v < 0].sum()
    k = int(np.floor(n * 0.05))
    srt = np.sort(v)
    s = {"n": n, "n_codes": int(t["code"].nunique()), "n_dates": int(t["date"].nunique()),
         "mean": float(v.mean()), "median": float(np.median(v)), "win_rate": float((v > 0).mean()),
         "profit_factor": float(pos / neg) if neg > 0 else np.inf, "avg_days": float(t["days"].mean()),
         "mean_drop_top5": _drop_top(v, 0.05), "mean_drop_top10": _drop_top(v, 0.10),
         "trim5_both": float(srt[k:n - k].mean()) if n - 2 * k > 0 else np.nan}
    yr = t.groupby("year")["net_pct"].agg(["size", "mean", "median"])
    s["by_year"] = {y: {"n": int(r["size"]), "mean": float(r["mean"]), "median": float(r["median"])}
                    for y, r in yr.iterrows()}
    ok = yr[yr["size"] >= MIN_YEAR_N]
    s["years_counted"] = int(len(ok))
    s["pos_year_ratio"] = float((ok["mean"] > 0).mean()) if len(ok) else np.nan
    s["worst_year_mean"] = float(ok["mean"].min()) if len(ok) else np.nan
    m = t.groupby(t["date"].str[:7])["net_pct"].mean().sort_index().to_numpy()
    cum = np.cumsum(m)
    peak = np.maximum.accumulate(np.concatenate([[0.0], cum]))[1:]
    s["monthly_max_dd"] = float((peak - cum).max())
    run = best = 0
    for x in m:
        run = run + 1 if x < 0 else 0
        best = max(best, run)
    s["max_losing_months"] = int(best)
    tot = v.sum()
    ysum = t.groupby("year")["net_pct"].sum()
    csum = t.groupby("code")["net_pct"].sum().sort_values(ascending=False)
    s["top_year_share"] = float(ysum.max() / tot) if tot > 0 else np.nan
    s["top5_codes_share"] = float(csum.head(5).sum() / tot) if tot > 0 else np.nan
    if ci:
        g = t.groupby("date")["net_pct"].agg(["sum", "size"])
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(g), size=(reps, len(g)))
        sm, ct = g["sum"].to_numpy()[idx].sum(1), g["size"].to_numpy()[idx].sum(1)
        b = sm / ct
        s["ci95_date_cluster"] = (float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5)))
    return s


def passes(s: dict, pos_years: float, worst_year: float) -> bool:
    """硬門檻：刪前 5% 最賺後平均 > 0；另加正報酬年份比例與最差年門檻。"""
    return (s.get("mean_drop_top5", np.nan) > 0 and s.get("pos_year_ratio", np.nan) >= pos_years
            and s.get("worst_year_mean", np.nan) >= worst_year)
