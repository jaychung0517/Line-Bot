"""SHA256-locked, preregistered historic-exit code cohort selector.

Research-only: no network, market-price requests, security-master assumptions,
return ranking, trading, or licensed data redistribution.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

from research_backtest.finmind_twse_historic_exit_crosswalk import (
    FIELDS, FLAGS, FIN_RUN, PIN, TWSE_RUN, is_candidate_code
)

ARCHIVE_SHA256 = "77fe2e6e3c08478840007fc256ff5f4398b2d895fb3b5473f2534c375be46f97"
ARCHIVE_RUN = 43186139361
ARCHIVE_ARTIFACT = 13928975877
SEED = "tw-volume-historic-pilot-v1"
PERIODS = ((2006, 2010), (2011, 2015), (2016, 2020), (2021, 2025))
COHORTS = ("BOTH_DATE_AGREE", "FINMIND_ONLY_VENUE_UNVERIFIED")
OFFICIAL_ONLY = "OFFICIAL_TWSE_ONLY_CODE_REVIEW"
STATE = "PREREGISTERED_HISTORIC_EXIT_CODE_EPISODES_SELECTION_ONLY"
SOURCE_STATE = "TWSE_FINMIND_RETROSPECTIVE_DELIST_CODE_CROSSCHECK_ONLY"
ARCHIVE_MEMBERS = frozenset({
    "historic_exit_code_candidate_crosswalk.csv", "manifest.json", "quality_gate.json"
})
REQUIRED_SUMMARY = {
    "union_code_format_candidate_n": 262,
    "concordant_same_code_same_exit_day_n": 144,
    "finmind_only_venue_unverified_n": 117,
    "twse_only_code_review_n": 1,
    "source_exit_date_conflict_n": 0,
    "finmind_code_format_candidate_n": 261,
    "twse_code_format_candidate_n": 145,
}


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def canonical_json(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def strict_day(value: str) -> dt.date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Invalid ISO date literal")
    day = dt.date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("Non-canonical date literal")
    return day


def request_window(exit_day: dt.date) -> tuple[str, str]:
    """Pre-exit source bounds, not a claim that any day is actually tradable."""
    try:
        eight_years = exit_day.replace(year=exit_day.year - 8)
    except ValueError:  # Feb 29 in a leap year
        eight_years = exit_day.replace(year=exit_day.year - 8, day=28)
    first = max(dt.date(2004, 1, 1), eight_years)
    last = exit_day - dt.timedelta(days=1)
    if first > last:
        raise ValueError("Impossible price history interval")
    return first.isoformat(), last.isoformat()


def read_archived_crosswalk(blob: bytes, *, expected_digest: str = ARCHIVE_SHA256,
                            expected_population: bool = True):
    """Validate ZIP bytes BEFORE inspecting inner manifest, derived CSV or flags.

    The alternate expected digest / synthetic population are for direct offline
    unit tests; command-line use always pins the production archive and 262 rows.
    """
    if not blob or len(blob) > 1_000_000 or digest(blob) != expected_digest:
        raise ValueError("Pinned crosswalk artifact ZIP SHA256 or bounded length mismatch")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            infos = archive.infolist()
            names = [x.filename for x in infos if not x.is_dir()]
            if (set(names) != ARCHIVE_MEMBERS or len(names) != len(ARCHIVE_MEMBERS)
                or any(x.is_dir() or ((x.external_attr >> 16) & 0o170000) == 0o120000
                       for x in infos)):
                raise ValueError("Archive path set changed or archive contains symlink")
            pieces = {name: archive.read(name) for name in ARCHIVE_MEMBERS}
            if any(len(p) > 500_000 for p in pieces.values()):
                raise ValueError("Oversized inner archive member")
    except (zipfile.BadZipFile, RuntimeError, KeyError, OSError) as exc:
        raise ValueError("Invalid crosswalk archive ZIP/CRC") from exc

    manifest = json.loads(pieces["manifest.json"])
    gate = json.loads(pieces["quality_gate.json"])
    csv_bytes = pieces["historic_exit_code_candidate_crosswalk.csv"]
    if (manifest.get("state") != SOURCE_STATE
        or manifest.get("source_runs") != {"finmind": FIN_RUN, "official_twse": TWSE_RUN}
        or manifest.get("source_file_sha256") != PIN
        or manifest.get("date_window") != {"first": "2006-01-01", "last": "2025-12-31"}
        or manifest.get("derived_csv_sha256") != digest(csv_bytes)
        or manifest.get("derived_csv_bytes") != len(csv_bytes)
        or manifest.get("finmind_source_is_noncommercial_private") is not True
        or any(manifest.get(key) is not False for key in FLAGS)):
        raise ValueError("Original crosswalk manifest/SHA/provider-rights gate mismatch")
    if (gate.get("status") != "STOP_REVIEW_REQUIRED"
        or gate.get("exit_code") != 3
        or gate.get("errors") != []
        or gate.get("full_market_volume_pattern_profitability_verified") is not False
        or gate.get("ordinary_common_stock_and_venue_verified") is not False
        or gate.get("historical_security_master_pit_verified") is not False):
        raise ValueError("Original crosswalk quality gate not independently valid")
    summary = manifest.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("Crosswalk missing source census")
    if expected_population and any(summary.get(k) != v for k, v in REQUIRED_SUMMARY.items()):
        raise ValueError("262-code crosswalk frozen denominators differ")

    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"), newline=""))
    if tuple(reader.fieldnames or ()) != tuple(FIELDS):
        raise ValueError("Crosswalk column schema changed")
    rows = list(reader)
    counts = Counter()
    for row in rows:
        code = row["stock_id"]
        group = row["code_exit_alignment"]
        if not is_candidate_code(code) or group not in (*COHORTS, OFFICIAL_ONLY):
            raise ValueError("Unrecognized candidate code or conflicting provenance")
        fin, twse = row["finmind_exit_date"], row["twse_official_exit_date"]
        if group == COHORTS[0]:
            if not fin or fin != twse:
                raise ValueError("BOTH_DATE_AGREE has unmatched exit date")
        elif group == COHORTS[1]:
            if not fin or twse:
                raise ValueError("FinMind-only incorrectly assigned official venue")
        elif not twse or fin:
            raise ValueError("Official-only exit inconsistent")
        day = strict_day(fin or twse)
        if not 2006 <= day.year <= 2025:
            raise ValueError("Exit outside frozen study window")
        for flag in ("historic_equity_security_type_verified",
                     "true_issuer_identity_verified",
                     "historic_listed_ordinary_share_day_verified"):
            if row[flag] != "False":
                raise ValueError("Unverified historical issuer/ordinary-share promoted")
        expected_venue = "False" if group == COHORTS[1] else "True"
        if row["historical_venue_at_exit_verified"] != expected_venue:
            raise ValueError("Source historic venue flag mismatch")
        counts[group] += 1
    if len(rows) != len({(r["stock_id"], r["finmind_exit_date"],
                         r["twse_official_exit_date"]) for r in rows}):
        raise ValueError("Duplicate code-date row")
    if rows != sorted(rows, key=lambda r: r["stock_id"]):
        raise ValueError("Archived crosswalk row ordering altered")
    if expected_population and (
        len(rows) != 262
        or counts[COHORTS[0]] != 144
        or counts[COHORTS[1]] != 117
        or counts[OFFICIAL_ONLY] != 1
        or summary.get("official_twse_only_codes") != ["2432"]
    ):
        raise ValueError("Crosswalk CSV counts disagree with source census")
    return rows, {"archive_sha256": digest(blob),
                  "source_csv_sha256": digest(csv_bytes),
                  "source_manifest_sha256": digest(pieces["manifest.json"]),
                  "source_gate_sha256": digest(pieces["quality_gate.json"]),
                  "source_counts": dict(sorted(counts.items()))}


def choose(rows):
    """Pure selection; no outcomes, historical price bars, provider API or RNG."""
    buckets = {f"{lo}-{hi}|{cohort}": [] for lo, hi in PERIODS for cohort in COHORTS}
    official_only = []
    for row in rows:
        code, group = row["stock_id"], row["code_exit_alignment"]
        if not is_candidate_code(code):
            raise ValueError("Non-candidate security code")
        if group == OFFICIAL_ONLY:
            official_only.append({"stock_id": code, "retrospective_exit_date":
                                  strict_day(row["twse_official_exit_date"]).isoformat()})
            continue
        if group not in COHORTS:
            raise ValueError("Unregistered provenance cohort")
        day = strict_day(row["finmind_exit_date"])
        if group == COHORTS[0] and row["twse_official_exit_date"] != day.isoformat():
            raise ValueError("Nonconcordant official exit date")
        if group == COHORTS[1] and row["twse_official_exit_date"]:
            raise ValueError("FinMind-only has official TWSE exit date")
        interval = next(((lo, hi) for lo, hi in PERIODS if lo <= day.year <= hi), None)
        if interval is None:
            raise ValueError("Outside frozen 2006–2025 periods")
        stratum = f"{interval[0]}-{interval[1]}|{group}"
        ranked = digest(f"{SEED}|{stratum}|{code}|{day.isoformat()}".encode("utf-8"))
        start, end = request_window(day)
        buckets[stratum].append({
            "stock_id": code, "retrospective_exit_date": day.isoformat(),
            "source_alignment": group, "stratum": stratum,
            "selection_sha256": ranked, "request_start": start, "request_end": end,
            "issuer_identity": "NOT_VERIFIED", "ordinary_share": "NOT_VERIFIED",
            "historic_venue_and_session_pit": "NOT_VERIFIED",
            "corporate_actions_and_adjusted_returns": "NOT_VERIFIED",
        })
    selected = []
    coverage = []
    for stratum, candidates in buckets.items():
        candidates.sort(key=lambda x: (x["selection_sha256"], x["stock_id"],
                                       x["retrospective_exit_date"]))
        selected.extend(candidates[:2])
        coverage.append({"stratum": stratum, "candidate_n": len(candidates),
                         "selected_n": min(2, len(candidates)),
                         "shortfall_n": max(0, 2 - len(candidates))})
    if len(selected) > 16 or sum(x["selected_n"] for x in coverage) != len(selected):
        raise ValueError("Preregistered two-per-stratum selection exceeded")
    if len(selected) != len({(r["stock_id"], r["retrospective_exit_date"])
                            for r in selected}):
        raise ValueError("Duplicate selected code-date episode")
    official_only.sort(key=lambda r: (r["stock_id"], r["retrospective_exit_date"]))
    return selected, coverage, official_only


def make_outputs(blob: bytes) -> dict[str, bytes]:
    rows, origin = read_archived_crosswalk(blob)
    selected, coverage, official_only = choose(rows)
    cohort_bytes = canonical_json(selected)
    manifest = {
        "schema_version": 1, "state": STATE, "quality_status": "STOP_REVIEW_REQUIRED",
        "selection_protocol": SEED,
        "preregistration_frozen_parent_main": "30963c8b929b93e45ad268e21e1f7dde2e710c67",
        "preregistration_path": "research_backtest/HISTORIC_EXIT_COHORT_PREREGISTRATION.md",
        "original_source_run": ARCHIVE_RUN, "original_source_artifact": ARCHIVE_ARTIFACT,
        "original_artifact_zip_sha256": ARCHIVE_SHA256,
        "verified_inputs": origin, "source_candidate_rows_n": len(rows),
        "strata": coverage, "selected_n": len(selected),
        "official_twse_only_unmixed_n": len(official_only),
        "official_twse_only_unmixed": official_only,
        "cohort_file_sha256": digest(cohort_bytes),
        "cohort_file_bytes": len(cohort_bytes),
        "provider_price_calls_made": 0,
        "uses_returns_or_volume_to_select": False,
        "exit_date_is_retrospective_sample_bound_not_pit_signal": True,
        "finmind_source_rights": "FREE_PRIVATE_NONCOMMERCIAL_ONLY",
        "unverified_external_gates": [
            "historical_issuer_day_pit_universe", "ordinary_share_identity",
            "venue_and_session_or_halts_pit", "corporate_action_total_return",
            "source_license_and_permanent_restore", "realistic_fills_and_net_pnl"
        ],
    }
    gate = {
        "status": "STOP_REVIEW_REQUIRED", "errors": [],
        "source_zip_and_inner_manifest_verified": True,
        "preregistered_selection_reproducible": True,
        "sample_is_verified_common_stock_or_pit_universe": False,
        "full_market_pattern_profitability_verified": False,
        "new_market_data_fetched": False,
        "selected_n": len(selected),
    }
    return {"cohort.json": cohort_bytes,
            "manifest.json": canonical_json(manifest),
            "quality_gate.json": canonical_json(gate)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    blob = args.archive.read_bytes()
    expected = make_outputs(blob)
    if args.verify:
        for filename, content in expected.items():
            file = args.out / filename
            if file.is_symlink() or not file.is_file() or file.read_bytes() != content:
                raise ValueError("Immutable cohort independently replayed bytes differ: " + filename)
    else:
        args.out.mkdir(parents=True, exist_ok=False)
        for filename, content in expected.items():
            with (args.out / filename).open("xb") as file:
                file.write(content)
    manifest = json.loads(expected["manifest.json"])
    print(json.dumps({"status": "COHORT_ARCHIVE_AND_SELECTION_VERIFIED",
                      "selected_n": manifest["selected_n"],
                      "unverified_market_quality": "STOP_REVIEW_REQUIRED",
                      "verified_replay": args.verify}, sort_keys=True))


if __name__ == "__main__":
    main()
