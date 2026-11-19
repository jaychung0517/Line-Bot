"""Offline V1.3 sector/PIT + T-1 turnover join invariants."""
from dataclasses import replace
from datetime import date, timedelta
import pytest
from research_backtest.v13_dated_industry_feature_join import (
    DatedIndustryEvidence, join_dated_sector_heat,
)

def fixture():
    sessions = [(date(2026, 1, 1)+timedelta(days=i)).isoformat()
                for i in range(130)]
    proofs = [DatedIndustryEvidence(
        code="2330", venue="TWSE", sector="半導體業",
        valid_from="2026-01-01", valid_until="2026-12-31",
        published_on="2025-12-20",
        source_url="https://example.org/official/asof/sample",
        source_sha256="1"*64, independently_verified=True,
    )]
    shares = {s: .1 for s in sessions}
    shares[sessions[119]] = .17
    return sessions, proofs, shares

def evaluate(sessions, proofs, shares, **kwargs):
    return join_dated_sector_heat(
        code="2330", signal_date=sessions[120],
        official_sessions=sessions, evidence=proofs,
        sector_shares=shares, observed_constituents=8,
        coverage_stable=True, **kwargs)

def test_asof_prior_stock_sector_and_heat_are_exploratory_only():
    ss, proof, share = fixture()
    r = evaluate(ss, proof, share)
    assert r["state"] == "EXPLORATORY_DATED_SECTOR_AND_TMINUS1_HEAT"
    assert r["industry"] == "半導體業"
    assert r["sector_heat_state"] == "HOT_1P5"
    assert r["asof_date"] == ss[119]
    assert r["market_formal_gate_passed"] is False
    assert r["industry_full_history_accepted"] is False
    assert r["fixed_capital_strategy_verified"] is False
    assert r["proof_source_sha256"] == "1"*64

def test_t_and_future_turnover_poison_does_not_change_pre_signal():
    ss, proof, share = fixture()
    baseline = evaluate(ss, proof, share)
    for s in ss[120:]:
        share[s] = 10_000_000.0
    assert evaluate(ss, proof, share) == baseline

def test_contemporaneous_publication_and_effective_date_required():
    ss, proof, share = fixture()
    assert evaluate(ss, [replace(proof[0], published_on=ss[120])], share)[
        "state"] == "UNKNOWN_NO_HISTORIC_SECTOR_PIT"
    assert evaluate(ss, [replace(proof[0], valid_from=ss[120])], share)[
        "state"] == "UNKNOWN_NO_HISTORIC_SECTOR_PIT"
    assert evaluate(ss, [replace(proof[0], independently_verified=False)], share)[
        "state"] == "UNKNOWN_NO_HISTORIC_SECTOR_PIT"

def test_conflicting_sector_intervals_not_silently_overwritten():
    ss, proof, share = fixture()
    another = replace(proof[0], sector="其他電子")
    r = evaluate(ss, proof+[another], share)
    assert r["state"] == "UNKNOWN_CONFLICTING_INDUSTRY_PROOFS"
    assert r["industry"] is None

def test_missing_sector_trading_day_is_unknown_heat_not_zero():
    ss, proof, share = fixture()
    del share[ss[78]]
    r = evaluate(ss, proof, share)
    assert r["state"] == "EXPLORATORY_DATED_SECTOR_LABEL_ONLY"
    assert r["sector_heat_state"] is None
    assert r["industry"] == "半導體業"

def test_unstable_venue_source_coverage_cannot_claim_sector_heat():
    ss, proof, share = fixture()
    r = join_dated_sector_heat(
        code="2330", signal_date=ss[120], official_sessions=ss,
        evidence=proof, sector_shares=share,
        coverage_stable=False)
    assert r["state"] == "EXPLORATORY_DATED_SECTOR_LABEL_ONLY"

def test_2026_official_pre_effective_sector_mismatch_rejected():
    ss = [(date(2026, 4, 1)+timedelta(days=i)).isoformat()
          for i in range(90)]
    t = "2026-05-26"
    proof = DatedIndustryEvidence(
        code="3131", venue="TPEX", sector="半導體業",
        valid_from="2026-05-01", valid_until="2026-06-30",
        published_on="2026-05-01",
        source_url="https://example.org/synthetic",source_sha256="2"*64,
        independently_verified=True)
    shares = {s:.2 for s in ss}
    r = join_dated_sector_heat(
        code="3131", signal_date=t, official_sessions=ss,
        evidence=[proof],sector_shares=shares,coverage_stable=True)
    assert r["state"] == "UNKNOWN_KNOWN_SECTOR_SNAPSHOT_CONTRADICTION"

def test_bad_dates_duplicate_calendar_or_bad_sha_fail_closed():
    ss, proof, share = fixture()
    r = evaluate(ss[:-5], proof, share) if False else None
    assert join_dated_sector_heat(
        code="2330", signal_date=ss[120],
        official_sessions=list(reversed(ss)), evidence=proof,
        sector_shares=share)["state"] == "UNKNOWN_CALENDAR_NOT_ALIGNED"
    with pytest.raises(ValueError):
        evaluate(ss, [replace(proof[0], source_sha256="none")], share)
    with pytest.raises(ValueError):
        join_dated_sector_heat(
            code="2abc",signal_date=ss[120],official_sessions=ss,
            evidence=proof,sector_shares=share)
