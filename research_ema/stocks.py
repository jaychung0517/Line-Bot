"""Special EMA long/short swing: one independent account per individual stock (design §5).

Usage
  python -m research_ema.stocks --data V2_ARTIFACT_DIR --factors research_v2/data/adj_factors.parquet --out OUT [--jobs 4] [--limit N]
Outputs (contain FinMind-licensed derived per-trade data; not committed to GitHub)
  stocks_metrics.parquet: one row per stock × version (8 versions + bh_main + bh_cons)
  stocks_trades.parquet : one row per trade per leg
  stocks_manifest.json
"""
import argparse
import hashlib
import json
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from research_ema.engine import Bars, Costs, Rules, buy_hold, curve_metrics, simulate, yearly_returns

WARM = 69                      # 3 × 23
MIN_EVAL = 250                 # need at least 250 bars after warmup to count in "beats buy-and-hold"
MIN_LIQ_SHARE = 0.5            # and at least half of evaluation bars must meet the liquidity threshold
LIQ = 1_000_000                # 5-day average volume (shares)
DROP = ["F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC", "F_EMERGING"]
COST = {"main": Costs(fee=0.001425 * 0.28, sell_tax=0.003, borrow=0.0008),
        "cons": Costs(fee=0.001425, sell_tax=0.003, borrow=0.0008, slip_ticks=1)}
VERSIONS = [(f"{m}_{g}_{k}", Rules(mode=m, giveback=g), COST[k])
            for m in ("both", "long") for g in ("base", "step") for k in ("main", "cons")]
YEARS = [str(y) for y in range(2016, 2027)]


def _tick(p: np.ndarray) -> np.ndarray:
    return np.select([p < 10, p < 50, p < 100, p < 500, p < 1000], [0.01, 0.05, 0.1, 0.5, 1.0], 5.0)


def clean_panel(panel: pd.DataFrame) -> pd.DataFrame:
    """Backward-adjust (multiply by the factors of all later events), 5-day liquidity incl. zero-volume days, then drop bad rows."""
    df = panel.sort_values(["code", "date"]).reset_index(drop=True)
    later = df.groupby("code")["factor"].transform(lambda s: s[::-1].cumprod()[::-1])
    mult = later / df["factor"]
    for k in ("open", "high", "low", "close"):
        df["adj_" + k] = df[k] * mult
    v = df["volume"].astype(float).clip(lower=0)
    df["liq"] = (v.groupby(df["code"]).transform(lambda s: s.rolling(5).mean()) >= LIQ).to_numpy()
    df["tick_adj"] = _tick(df["open"].to_numpy(float)) * mult
    keep = ~df[[f for f in DROP if f in df.columns]].any(axis=1)
    return df[keep].reset_index(drop=True)


def stock_bars(g: pd.DataFrame) -> Bars:
    c = g["adj_close"].to_numpy(float)
    h, lo = g["adj_high"].to_numpy(float), g["adj_low"].to_numpy(float)
    return Bars(date=g["date"].to_numpy(str), o=g["adj_open"].to_numpy(float), h=h, l=lo, c=c, sc=c, sh=h, sl=lo,
                tick=g["tick_adj"].to_numpy(float), can_enter=g["liq"].to_numpy(bool), roll=np.zeros(len(g), bool))


def _row(code, version, dates, eq, inm, n_eval, liq_share):
    m = curve_metrics(dates, eq, inm)
    y = yearly_returns(dates, eq)
    return {"code": code, "version": version, "start_date": dates[0], "end_date": dates[-1], "bars": n_eval,
            **m, "liq_share": liq_share, "eligible": bool(n_eval >= MIN_EVAL and liq_share >= MIN_LIQ_SHARE), **{f"y{k}": y.get(k, np.nan) for k in YEARS}}


def run_stock(code: str, g: pd.DataFrame) -> tuple[list[dict], list[dict]]:
    if len(g) < WARM + 1:
        return [], []
    b = stock_bars(g)
    dates = b.date[WARM:]
    n_eval = len(dates) - 1
    liq_share = float(np.mean(b.can_enter[WARM:]))
    rows, trades = [], []
    for name, rules, costs in VERSIONS:
        eq, inm, tr = simulate(b, WARM, rules, costs)
        rows.append(_row(code, name, dates, eq, inm, n_eval, liq_share))
        trades += [{"code": code, "version": name, **t} for t in tr]
    for k in ("main", "cons"):
        eq = buy_hold(b, WARM, COST[k])
        rows.append(_row(code, f"bh_{k}", dates, eq, np.r_[False, np.ones(len(eq) - 1, bool)], n_eval, liq_share))
    return rows, trades


def _job(item):
    return run_stock(*item)


def run_all(data_dir: Path, factors: Path, out: Path, jobs: int = 4, limit: int = 0) -> None:
    from research_v2.mainline.events import load_panel
    t0 = time.time()
    panel, _ = load_panel(data_dir, factors)
    df = clean_panel(panel)
    groups = [(c, g.reset_index(drop=True)) for c, g in df.groupby("code", sort=True)]
    if limit:
        groups = groups[:limit]
    rows, trades = [], []
    with Pool(jobs) as p:
        for r, tr in p.imap_unordered(_job, groups, chunksize=8):
            rows += r
            trades += tr
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).sort_values(["code", "version"]).to_parquet(out / "stocks_metrics.parquet", index=False)
    pd.DataFrame(trades).to_parquet(out / "stocks_trades.parquet", index=False)
    sha = hashlib.sha256((data_dir / "stock_daily.parquet").read_bytes()).hexdigest()
    (out / "stocks_manifest.json").write_text(json.dumps({
        "stock_daily_sha256": sha, "codes": len(groups), "rows_clean": int(len(df)), "metric_rows": len(rows),
        "trades": len(trades), "seconds": round(time.time() - t0, 1)}, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--factors", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    run_all(a.data, a.factors, a.out, a.jobs, a.limit)


if __name__ == "__main__":
    main()
