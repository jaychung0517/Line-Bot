"""主線 V2：條件卡統計（各期間 × 主成本／保守成本），供總結報告重現。

用法
  python -m research_v2.mainline.cards --build BUILD_DIR --combo "252日位階=80-100 & ..." --exit SL10_TP20
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.metrics import summarize
from research_v2.mainline.study_a import FACTORS, PATTERNS, _period_mask, combo_mask

KEYS = ["n", "n_codes", "mean", "median", "win_rate", "mean_drop_top5", "mean_drop_top10", "pos_year_ratio",
        "worst_year_mean", "monthly_max_dd"]


def card_stats(ev: pd.DataFrame, trades: pd.DataFrame, combo: str, exit_id: str,
               factors=FACTORS, patterns=PATTERNS) -> pd.DataFrame:
    """ev：與方案 A 相同的母體（first_in_20d、非右設限、可進場）；trades：含 ev_id、cost、exit_id、status、net_pct。"""
    m = combo_mask(ev, combo, factors, patterns)
    t = trades[(trades["exit_id"] == exit_id) & (trades["status"] == "OK")]
    rows = []
    for cost in ("main", "cons"):
        v = ev["ev_id"].map(t[t["cost"] == cost].set_index("ev_id")["net_pct"]).to_numpy(float)
        for period in ("train", "validate", "holdout", "all"):
            per = np.ones(len(ev), bool) if period == "all" else _period_mask(ev, period)
            mk = m & per & np.isfinite(v)
            sub = ev.loc[mk, ["date", "year", "code"]].assign(net_pct=v[mk], days=0)
            s = summarize(sub, ci=True)
            if s["n"] == 0:
                continue
            row = {"combo": combo, "exit_id": exit_id, "cost": cost, "period": period, **{k: s[k] for k in KEYS}}
            row["ci_lo"], row["ci_hi"] = s["ci95_date_cluster"]
            row["by_year"] = {y: round(d["mean"], 2) for y, d in s["by_year"].items()}
            rows.append(row)
    return pd.DataFrame(rows)


def main():
    from research_v2.mainline.study_a import load_inputs
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--combo", required=True, action="append")
    ap.add_argument("--exit", required=True, action="append")
    a = ap.parse_args()
    ev, _ = load_inputs(Path(a.build))
    tr = pd.read_parquet(Path(a.build) / "trades.parquet", columns=["ev_id", "cost", "exit_id", "status", "net_pct"])
    for combo, ex in zip(a.combo, a.exit):
        print(card_stats(ev, tr, combo, ex).round(2).to_string())


if __name__ == "__main__":
    main()
