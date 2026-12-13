"""Offline exploratory net-percentage stability screen (V1.3).

Reads SHA-proven PRIVATE derived CSVs; does not call FinMind, trade, compute
net_R, or assert that completed-only results are a real portfolio.
The 2025pre slice HAS ALREADY BEEN SEEN in exploratory work: this is a
pseudo-forward diagnostic, NOT an untouched out-of-sample evaluation.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

REQUIRED = frozenset((
    "feature_ids", "market_state", "stock_above_ema20", "volume_band",
    "signals_all", "closed_all", "mean_completed_netpct",
    "median_completed_netpct_only_for_eligible",
    "2022_completed_meanpct", "2023_completed_meanpct",
    "2024_completed_meanpct", "2025pre_completed_meanpct",
    "2025pre_completed", "eligible_min_n", "robust_coverage_2022_2024",
    "source_validation", "status",
))
ALLOWED_SOURCE = "FINMIND_TAIEX_PRICE_UNOFFICIAL_FULL_ACCEPTANCE_FALSE"
ALLOWED_STATUS = "POSTHOC_EXPLORATORY_ONLY"
KEYS = ("feature_ids", "market_state", "stock_above_ema20", "volume_band")
STRESS_KEYS = {
    "drop_top5pct_mean_pct", "signal_n", "completed_n",
    "median_closed_equiv_pct",
}
PRIMARY_PERCENT = "mean_completed_netpct"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def numeric(row: dict, field: str) -> float:
    try:
        value = float(row[field])
    except (TypeError, ValueError, KeyError, OverflowError):
        raise ValueError("Missing/non-numeric net-percentage field: " + field) from None
    if not math.isfinite(value):
        raise ValueError("Nonfinite net-percentage field: " + field)
    return value


def key(row: dict) -> tuple[str, ...]:
    return tuple(row[x] for x in KEYS)


def read_stress(path: Path) -> dict:
    stress = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        fields = set(r.fieldnames or ())
        if not STRESS_KEYS <= fields or not set(KEYS) <= fields:
            raise ValueError("Stress CSV provenance/schema missing")
        for row in r:
            k = key(row)
            if k in stress:
                raise ValueError("Duplicate stress cohort")
            stress[k] = row
    return stress


def analyze_percent(csv_path: Path, stress_path: Path | None = None) -> tuple[dict, list[dict]]:
    stats = {
        "all_combinations": 0,
        "eligible_combinations": 0,
        "eligible_positive_completed_mean_pct": 0,
        "eligible_positive_completed_median_pct": 0,
        "2022_2024_training_positive_each_year": 0,
        "2025pre_pseudo_forward_positive_after_train": 0,
        "positive_after_removing_largest_5pct_winners": 0,
    }
    stress = read_stress(stress_path) if stress_path else {}
    selected = []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not REQUIRED <= set(reader.fieldnames or ()):
            raise ValueError("Input CSV missing essential dates, percentages or source QA")
        if any("net_R" == x or x == "R" for x in reader.fieldnames or ()):
            raise ValueError("R must not enter net-percent exploratory analysis")
        seen = set()
        for row in reader:
            stats["all_combinations"] += 1
            k = key(row)
            if k in seen:
                raise ValueError("Duplicate cross-combination identity")
            seen.add(k)
            if row["source_validation"] != ALLOWED_SOURCE or row["status"] != ALLOWED_STATUS:
                raise ValueError("Unexpected source/acceptance certification")
            if row["eligible_min_n"] != "True" or row["robust_coverage_2022_2024"] != "True":
                continue
            signals, closed = int(row["signals_all"]), int(row["closed_all"])
            if signals < 120 or closed < 60 or closed > signals:
                raise ValueError("Coverage gate disagrees with actual signal denominator")
            stats["eligible_combinations"] += 1
            overall = numeric(row, PRIMARY_PERCENT)
            median = numeric(row, "median_completed_netpct_only_for_eligible")
            years = [numeric(row, x + "_completed_meanpct")
                     for x in ("2022", "2023", "2024", "2025pre")]
            if overall > 0:
                stats["eligible_positive_completed_mean_pct"] += 1
            if median > 0:
                stats["eligible_positive_completed_median_pct"] += 1
            if not all(y > 0 for y in years[:3]):
                continue
            stats["2022_2024_training_positive_each_year"] += 1
            if years[3] <= 0 or int(row["2025pre_completed"]) < 10:
                continue
            stats["2025pre_pseudo_forward_positive_after_train"] += 1
            item = {
                "feature_ids": row["feature_ids"],
                "market_state": row["market_state"],
                "stock_above_ema20": row["stock_above_ema20"],
                "volume_band": row["volume_band"],
                "signals": signals, "completed": closed,
                "completion_pct": round(100.0 * closed / signals, 3),
                "mean_completed_old_equivalent_net_pct": overall,
                "median_completed_old_equivalent_net_pct": median,
                "training_2022_2024_min_pct": min(years[:3]),
                "pseudo_forward_2025pre_mean_pct": years[3],
                "source": "HISTORICAL_DERIVED_ONLY_NOT_NEW_FILL_LEDGER",
                "real_money_comparison": False,
                "independent_oos_proven": False,
                "formal_alpha_proven": False,
            }
            if stress:
                rec = stress.get(k)
                if rec is None or int(rec["signal_n"]) != signals or int(rec["completed_n"]) != closed:
                    raise ValueError("Posthoc tail stress identity/count mismatch")
                tail = numeric(rec, "drop_top5pct_mean_pct")
                item["drop_top5pct_winner_mean_pct"] = tail
                if tail > 0:
                    stats["positive_after_removing_largest_5pct_winners"] += 1
            selected.append(item)
    if stress and len(stress) != len(selected):
        raise ValueError("Stress test must cover exactly all positive four-year groups")
    selected.sort(key=lambda x: (
        -(x.get("drop_top5pct_winner_mean_pct", float("-inf")) > 0),
        -x.get("drop_top5pct_winner_mean_pct", -999999),
        -x["training_2022_2024_min_pct"],
        -x["completion_pct"],
    ))
    report = {
        "source_main_csv_sha256": sha256(csv_path),
        "stress_csv_sha256": sha256(stress_path) if stress_path else None,
        "candidate_counts": stats,
        "ranking_basis": "COMPLETED_MODEL_EQUIVALENT_NET_PERCENT_ONLY_NO_R",
        "2025pre_is_independent_oos": False,
        "missing_or_unclosed_treated_as_zero_pct": False,
        "official_market_price_pit_accepted": False,
        "issuer_rights_pit_accepted": False,
        "full_cash_portfolio_measured": False,
        "proven_long_term_positive_alpha": False,
        "notes": [
            "Groups reuse many of the same dates and stocks; multiple testing is severe.",
            "Positive completed-trade means do not account for right-censored positions.",
            "Old percentage proxy assumes past fee/tax model, not trade-leg verified fills.",
            "Only truly unseen future data can establish prospective robustness.",
        ],
    }
    return report, selected


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--summary-csv", type=Path, required=True)
    p.add_argument("--posthoc-stress-csv", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError("Refuse overwrite prior research run")
    report, candidates = analyze_percent(a.summary_csv, a.posthoc_stress_csv)
    a.out.mkdir(parents=True)
    (a.out / "percent_only_stability_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if candidates:
        with (a.out / "percent_only_posthoc_candidates.csv").open(
                "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(candidates[0]))
            writer.writeheader()
            writer.writerows(candidates)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
