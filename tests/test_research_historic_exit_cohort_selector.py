"""Synthetic-only tests for deterministic, pre-outcome historic-exit selector."""
import csv
import datetime as dt
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from research_backtest.finmind_twse_historic_exit_crosswalk import (
    FIELDS, FLAGS, FIN_RUN, PIN, TWSE_RUN
)
from research_backtest.historic_exit_cohort_selector import (
    ARCHIVE_SHA256, COHORTS, OFFICIAL_ONLY, PERIODS, SEED, SOURCE_STATE,
    canonical_json, choose, digest, read_archived_crosswalk, request_window
)


def candidate(code, date, group=COHORTS[0]):
    return {
        "stock_id": code, "code_exit_alignment": group,
        "finmind_exit_date": "" if group == OFFICIAL_ONLY else date,
        "twse_official_exit_date": date if group != COHORTS[1] else "",
        "historic_equity_security_type_verified": "False",
        "true_issuer_identity_verified": "False",
        "historic_listed_ordinary_share_day_verified": "False",
        "historical_venue_at_exit_verified": "False" if group == COHORTS[1] else "True",
    }


def archive_fixture(rows, mutate=None):
    """Synthetic, never representing a live provider archive."""
    src = io.StringIO(newline="")
    writer = csv.DictWriter(src, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = src.getvalue().encode()
    summary = {
        "union_code_format_candidate_n": len(rows),
        "concordant_same_code_same_exit_day_n": sum(
            r["code_exit_alignment"] == COHORTS[0] for r in rows),
        "finmind_only_venue_unverified_n": sum(
            r["code_exit_alignment"] == COHORTS[1] for r in rows),
        "twse_only_code_review_n": sum(
            r["code_exit_alignment"] == OFFICIAL_ONLY for r in rows),
        "source_exit_date_conflict_n": 0,
    }
    manifest = {
        "state": SOURCE_STATE,
        "source_runs": {"finmind": FIN_RUN, "official_twse": TWSE_RUN},
        "source_file_sha256": dict(PIN),
        "date_window": {"first": "2006-01-01", "last": "2025-12-31"},
        "derived_csv_sha256": digest(data), "derived_csv_bytes": len(data),
        "finmind_source_is_noncommercial_private": True,
        "summary": summary, **{k: False for k in FLAGS},
    }
    gate = {"status": "STOP_REVIEW_REQUIRED", "exit_code": 3, "errors": [],
            "full_market_volume_pattern_profitability_verified": False,
            "ordinary_common_stock_and_venue_verified": False,
            "historical_security_master_pit_verified": False}
    if mutate:
        mutate(manifest, gate)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("historic_exit_code_candidate_crosswalk.csv", data)
        z.writestr("manifest.json", canonical_json(manifest))
        z.writestr("quality_gate.json", canonical_json(gate))
    return out.getvalue()


def test_eight_strata_permutations_and_frozen_two_each():
    rows = []
    code = 1000
    for low, high in PERIODS:
        for group in COHORTS:
            for index in range(5):
                rows.append(candidate(str(code), f"{low + index}-06-12", group))
                code += 1
    first, cover, unmatched = choose(rows)
    assert len(first) == 16
    assert len(cover) == 8 and not unmatched
    assert all(item["candidate_n"] == 5 and item["selected_n"] == 2
               and item["shortfall_n"] == 0 for item in cover)
    assert first == choose(list(reversed(rows)))[0]
    # Unrelated ex-post outcomes/patterns must have no effect on ranking.
    decorated = [{**r, "future_return_percent": 999,
                  "volume_signal": bool(i % 2)} for i, r in enumerate(rows)]
    assert first == choose(decorated)[0]
    for row in first:
        assert row["selection_sha256"] == hashlib.sha256(
            f"{SEED}|{row['stratum']}|{row['stock_id']}|{row['retrospective_exit_date']}".encode()
        ).hexdigest()
        assert row["issuer_identity"] == "NOT_VERIFIED"
        assert row["ordinary_share"] == "NOT_VERIFIED"


def test_zero_and_underfull_strata_never_redistributed():
    selected, cover, official = choose([
        candidate("2432", "2008-09-01", OFFICIAL_ONLY),
        candidate("3080", "2014-01-02", COHORTS[1])
    ])
    assert len(selected) == 1
    assert len(official) == 1 and official[0]["stock_id"] == "2432"
    assert sum(x["shortfall_n"] for x in cover) == 15
    assert [x["selected_n"] for x in cover].count(0) == 7
    assert choose([])[0] == []
    assert len(choose([])[1]) == 8


def test_same_code_distinct_exit_episodes_not_stitched():
    rows = [candidate("3080", "2009-02-03", COHORTS[0]),
            candidate("3080", "2022-05-20", COHORTS[1])]
    selected, _, _ = choose(rows)
    assert len(selected) == 2
    assert selected[0]["stock_id"] == selected[1]["stock_id"] == "3080"
    assert selected[0]["retrospective_exit_date"] != selected[1]["retrospective_exit_date"]
    assert selected[0]["request_start"] != selected[1]["request_start"]


def test_history_window_leap_days_2004_floor_and_exclusive_exit():
    assert request_window(dt.date(2006, 1, 3)) == ("2004-01-01", "2006-01-02")
    assert request_window(dt.date(2025, 12, 31)) == ("2017-12-31", "2025-12-30")
    assert request_window(dt.date(2020, 2, 29)) == ("2012-02-29", "2020-02-28")
    assert request_window(dt.date(2016, 2, 29)) == ("2008-02-29", "2016-02-28")


def test_wrong_sha_even_with_valid_zip_fails_before_parse():
    blob = archive_fixture([candidate("3080", "2013-01-02")])
    with pytest.raises(ValueError, match="SHA256"):
        read_archived_crosswalk(blob)
    assert digest(blob) != ARCHIVE_SHA256


def test_synthetic_positive_zip_inner_source_and_rights_validation():
    blob = archive_fixture([candidate("3080", "2013-01-02")])
    rows, proof = read_archived_crosswalk(
        blob, expected_digest=digest(blob), expected_population=False)
    assert rows[0]["stock_id"] == "3080"
    assert proof["archive_sha256"] == digest(blob)
    assert proof["source_counts"][COHORTS[0]] == 1


def test_fail_closed_on_forged_source_manifest_and_quality_gate():
    row = [candidate("3080", "2013-01-02")]
    def forgery(m, g):
        m["source_file_sha256"]["fin_exit"] = "0" * 64
        g["errors"].append("source compromised")
    blob = archive_fixture(row, forgery)
    with pytest.raises(ValueError, match="manifest"):
        read_archived_crosswalk(blob, expected_digest=digest(blob),
                                expected_population=False)

    def forged_status(m, g):
        g["status"] = "SUCCESS"
    blob2 = archive_fixture(row, forged_status)
    with pytest.raises(ValueError, match="quality gate"):
        read_archived_crosswalk(blob2, expected_digest=digest(blob2),
                                expected_population=False)


def test_invalid_identity_or_unknown_code_and_date_stop():
    invalid = candidate("3080", "2013-01-02")
    invalid["historic_listed_ordinary_share_day_verified"] = "True"
    blob = archive_fixture([invalid])
    with pytest.raises(ValueError, match="issuer/ordinary"):
        read_archived_crosswalk(blob, expected_digest=digest(blob),
                                expected_population=False)
    with pytest.raises(ValueError, match="Non-candidate"):
        choose([candidate("9101", "2013-01-02")])
    with pytest.raises(ValueError, match="Outside"):
        choose([candidate("3080", "2026-01-01")])


def test_source_count_mismatch_rejected_before_sample():
    blob = archive_fixture([candidate("3080", "2013-01-02")])
    with pytest.raises(ValueError, match="denominators"):
        read_archived_crosswalk(blob, expected_digest=digest(blob))


def test_duplicate_row_and_nonconcordant_provenance_stops():
    row = candidate("3080", "2013-01-02")
    blob = archive_fixture([row, dict(row)])
    with pytest.raises(ValueError, match="Duplicate"):
        read_archived_crosswalk(blob, expected_digest=digest(blob),
                                expected_population=False)
    row2 = candidate("3080", "2013-01-02")
    row2["twse_official_exit_date"] = "2013-01-03"
    with pytest.raises(ValueError, match="Nonconcordant"):
        choose([row2])
