"""Synthetic regressions: exploratory % ranking must not substitute R or real NAV."""
import csv
from pathlib import Path
import pytest

from research_backtest import v13_percent_only_exploratory_stability as m

FIELDS = [
    "feature_ids", "market_state", "stock_above_ema20", "volume_band",
    "signals_all", "closed_all", "mean_completed_netpct",
    "median_completed_netpct_only_for_eligible",
    "2022_completed_meanpct", "2023_completed_meanpct",
    "2024_completed_meanpct", "2025pre_completed_meanpct",
    "2025pre_completed", "eligible_min_n", "robust_coverage_2022_2024",
    "source_validation", "status",
]


def write(path, rows, fields=FIELDS):
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def row(name="A", **kwargs):
    d = dict(
        feature_ids=name, market_state="ALL", stock_above_ema20="1",
        volume_band="[2,3)", signals_all=120, closed_all=60,
        mean_completed_netpct="0.8",
        median_completed_netpct_only_for_eligible="-0.4",
        **{
            "2022_completed_meanpct": ".4",
            "2023_completed_meanpct": ".3",
            "2024_completed_meanpct": ".2",
            "2025pre_completed_meanpct": ".1",
            "2025pre_completed": "12",
            "eligible_min_n": "True",
            "robust_coverage_2022_2024": "True",
            "source_validation": m.ALLOWED_SOURCE,
            "status": m.ALLOWED_STATUS,
        }
    )
    d.update(kwargs)
    return d


def test_cross_year_positive_and_completion_denominator_retained(tmp_path):
    path = tmp_path / "source.csv"
    write(path, [row(), row(name="B", **{"2025pre_completed_meanpct": "-0.1"})])
    report, selected = m.analyze_percent(path)
    stats = report["candidate_counts"]
    assert stats["all_combinations"] == 2
    assert stats["eligible_combinations"] == 2
    assert stats["2022_2024_training_positive_each_year"] == 2
    assert stats["2025pre_pseudo_forward_positive_after_train"] == 1
    assert len(selected) == 1
    assert selected[0]["completion_pct"] == 50.0
    assert selected[0]["median_completed_old_equivalent_net_pct"] == -0.4
    assert not report["proven_long_term_positive_alpha"]
    assert not report["2025pre_is_independent_oos"]
    assert report["ranking_basis"].endswith("NO_R")


def test_tail_stress_join_requires_identical_cohort_and_does_not_claim_proof(tmp_path):
    source, stress = tmp_path / "source.csv", tmp_path / "stress.csv"
    write(source, [row()])
    fields = list(m.KEYS) + ["drop_top5pct_mean_pct", "signal_n",
                             "completed_n", "median_closed_equiv_pct"]
    line = {k: row()[k] for k in m.KEYS}
    write(stress, [dict(line, drop_top5pct_mean_pct=".02",
                        signal_n=120, completed_n=60,
                        median_closed_equiv_pct="-0.4")], fields)
    report, items = m.analyze_percent(source, stress)
    assert report["candidate_counts"]["positive_after_removing_largest_5pct_winners"] == 1
    assert items[0]["drop_top5pct_winner_mean_pct"] == 0.02
    assert items[0]["real_money_comparison"] is False
    line["completed_n"] = 52
    write(stress, [dict(line,drop_top5pct_mean_pct=".02",
                        signal_n=120, median_closed_equiv_pct="-0.4")],fields)
    with pytest.raises(ValueError, match="identity/count"):
        m.analyze_percent(source, stress)


def test_never_use_r_input_for_profit_pct(tmp_path):
    path = tmp_path / "source.csv"
    write(path, [dict(row(), net_R=100)], FIELDS + ["net_R"])
    with pytest.raises(ValueError, match="R must not enter"):
        m.analyze_percent(path)


def test_bad_source_coverage_missing_and_nan_fail_closed(tmp_path):
    path = tmp_path / "source.csv"
    write(path, [row(source_validation="WRONG_SOURCE")])
    with pytest.raises(ValueError, match="certification"):
        m.analyze_percent(path)
    write(path, [row(mean_completed_netpct="nan")])
    with pytest.raises(ValueError, match="Nonfinite"):
        m.analyze_percent(path)
    write(path, [row(signals_all=2)])
    with pytest.raises(ValueError, match="Coverage gate"):
        m.analyze_percent(path)


def test_duplicate_combination_is_not_independent_evidence(tmp_path):
    path = tmp_path / "source.csv"
    write(path, [row(), row()])
    with pytest.raises(ValueError, match="Duplicate"):
        m.analyze_percent(path)
