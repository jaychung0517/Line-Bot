"""Cross-audit frozen 16-code T-1 pattern cohorts against 23 unverified Saturdays.

RESEARCH-ONLY SOURCE QUALITY: no new market HTTP, no trade simulation, no
outcome re-estimation, no selection or pattern efficacy/profit claims.
Input archives are owner-private, source-SHA-pinned derivative evidence.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

SATURDAY_ZIP_SHA = "c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
PATTERN_ZIP_SHA = "c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24"
SATURDAY_ARTIFACT_ID = 13993494627
PATTERN_ARTIFACT_ID = 13942492513
ORIGINAL_EVENTS = 2232
EXPECTED_PAIR_ROWS = 3371
EXPECTED_SENSITIVE_EVENTS = 72
EXPECTED_ANCHORS = 12
EXPECTED_SHIFTS = 60
SCHEMA = "FROZEN_16_TMINUS1_SEVEN_PATTERNS_SOURCE_SATURDAY_RISK_V1"
SATURDAY_EVENTS = "original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv"
PATTERN_EVENTS = "event_tminus1_patterns.csv"
MATCHED_PAIRS = "matched_nonspike_control_pairs.csv"
GROUPS = (
    "ALL_EVENTS",
    "LOW_POSITION",
    "BOTTOM_REVERSAL",
    "FVG",
    "NEW_20D_HIGH",
    "NEW_52W_HIGH",
    "BREAKOUT_MOMENTUM",
    "SUPPORT_RESISTANCE_FLIP",
)
# Actual seven pattern names are verified from the already-frozen original ledger
# at read time (below), not inferred from labels in this display list.

def sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()

def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")) + "\n").encode("utf-8")

def open_pinned(blob: bytes, wanted_sha: str, file_names: tuple[str, ...],
                digest_keys: tuple[str, ...]) -> tuple[list[bytes], dict]:
    if len(blob) > 15_000_000 or sha(blob) != wanted_sha:
        raise ValueError("Pinned private GitHub derived artifact ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or len(names) > 25:
            raise ValueError("Unexpected private archive ZIP members")
        if any(x.startswith("/") or ".." in Path(x).parts or
               x.endswith("/") or "\\" in x or "/" in x for x in names):
            raise ValueError("Unexpected unsafe original ZIP filename")
        for info in z.infolist():
            if info.file_size > 10_000_000 or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("Unsafe archived source")
        if not all(x in names for x in ("manifest.json",) + file_names):
            raise ValueError("Original required research files absent")
        manifest = json.loads(z.read("manifest.json"))
        outputs = [z.read(f) for f in file_names]
    for blob_part, field in zip(outputs, digest_keys):
        if manifest.get(field) != sha(blob_part):
            raise ValueError("Inner research source SHA mismatch: " + field)
    return outputs, manifest

def decode_csv(blob: bytes) -> list[dict]:
    text = blob.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Missing/duplicate CSV columns")
    return list(reader)

def truth(v: str) -> bool:
    if v == "True":
        return True
    if v == "False":
        return False
    raise ValueError("Unrecognized frozen boolean; never assume an unknown")

def key(record: dict, date_field: str) -> tuple[str, str]:
    return (record["stock_id"], record[date_field])

def aggregate(pattern_events: list[dict], saturday_events: list[dict],
              pairs: list[dict], pattern_groups: tuple[str, ...]) -> list[dict]:
    """Public output has only group counts, no private source code/date/returns."""
    if len(set(pattern_groups)) != len(pattern_groups):
        raise ValueError("Duplicate pattern groups")
    a = {key(r, "event_day"): r for r in pattern_events}
    b = {key(r, "original_frozen_event_T"): r for r in saturday_events}
    if len(a) != len(pattern_events) or len(b) != len(saturday_events) or set(a) != set(b):
        raise ValueError("Original 2232 event identity and date join mismatch")
    sensitive = set()
    anchors = set()
    shifts = set()
    for k, r in b.items():
        if truth(r["historical_venue_session_officially_verified"]) or truth(r["issuer_PIT_legality_and_order_fills_verified"]):
            raise ValueError("Unverified community Saturday was promoted to real trading")
        if not truth(r["no_source_prices_or_PnL_computed"]):
            raise ValueError("Original source-only date impact claims a PnL")
        anchor = truth(r["T_on_original_source_observed_non_XTAI_saturday"])
        shift = truth(r["any_candidate_horizon_date_changes"])
        if anchor and shift:
            raise ValueError("Invalid reference anchor double-counted as shifted")
        if anchor: anchors.add(k)
        if shift: shifts.add(k)
        if anchor or shift: sensitive.add(k)
    by_group = {}
    for pair in pairs:
        k = key(pair, "event_day")
        group = pair["group"]
        if k not in a or group not in ("ALL_EVENTS",) + pattern_groups:
            raise ValueError("Unrecognized frozen matched-control group or signal")
        if group != "ALL_EVENTS" and not truth(a[k][group]):
            raise ValueError("Matched group contradicts frozen T-1 pattern")
        v = (group, k)
        if v in by_group:
            raise ValueError("Duplicate source-control pair row")
        if pair["match_status"] not in (
            "MATCHED", "NO_VALID_CONTROL", "SOURCE_QA_EXCLUDED",
            "FORWARD_CENSORED_OR_INVALID"
        ):
            raise ValueError("Unknown matched source QA state")
        by_group[v] = pair
    out = []
    for group in ("ALL_EVENTS",) + pattern_groups:
        cohort = {k for k, r in a.items() if group == "ALL_EVENTS" or truth(r[group])}
        observed = {k for (label, k) in by_group if label == group}
        if cohort != observed:
            raise ValueError("Missing/extra pre-volume pattern-matched source keys")
        matched = {k for k in cohort if by_group[(group, k)]["match_status"] == "MATCHED"}
        qa = Counter(by_group[(group, k)]["match_status"] for k in cohort)
        risk = len(cohort & sensitive)
        out.append({
            "pattern_group": group,
            "frozen_events_n": len(cohort),
            "calendar_sensitive_n": risk,
            "calendar_sensitive_pct": round(100 * risk / len(cohort), 4) if cohort else None,
            "invalid_weekend_T_anchor_n": len(cohort & anchors),
            "shifted_Tplus1_3_5_candidate_date_n": len(cohort & shifts),
            "calendar_not_flagged_n": len(cohort - sensitive),
            "matched_nonspike_pairs_n": len(matched),
            "matched_pairs_calendar_sensitive_n": len(matched & sensitive),
            "matched_pairs_not_flagged_n": len(matched - sensitive),
            "source_qa_excluded_n": qa["SOURCE_QA_EXCLUDED"],
            "source_forward_censored_n": qa["FORWARD_CENSORED_OR_INVALID"],
            "no_valid_control_n": qa["NO_VALID_CONTROL"],
            "unverified_venue_and_real_fills": True,
            "no_calculated_profit_or_pattern_rank": True,
        })
    if len(a) == ORIGINAL_EVENTS and (len(sensitive), len(anchors), len(shifts)) != (
        EXPECTED_SENSITIVE_EVENTS, EXPECTED_ANCHORS, EXPECTED_SHIFTS
    ):
        raise ValueError("Pinned 72-event source calendar risk count drift")
    return out

def csv_blob(rows: list[dict]) -> bytes:
    f = io.StringIO(newline="")
    fields = list(rows[0])
    w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("utf-8")

def result(saturday_zip: bytes, pattern_zip: bytes) -> dict[str, bytes]:
    (s_sources,), s_manifest = open_pinned(saturday_zip, SATURDAY_ZIP_SHA,
        (SATURDAY_EVENTS,), ("event_csv_sha256",))
    (p_sources, pair_sources), p_manifest = open_pinned(pattern_zip, PATTERN_ZIP_SHA,
        (PATTERN_EVENTS, MATCHED_PAIRS), ("event_ledger_sha256", "pair_ledger_sha256"))
    s, p, pairs = map(decode_csv, (s_sources, p_sources, pair_sources))
    if len(s) != ORIGINAL_EVENTS or len(p) != ORIGINAL_EVENTS or len(pairs) != EXPECTED_PAIR_ROWS:
        raise ValueError("Historic original event/matched pair denominator changed")
    if (s_manifest.get("count_summary", {}).get("total_distinct_original_events_with_shift_or_weekend_anchor")
            != EXPECTED_SENSITIVE_EVENTS or
        p_manifest.get("summary", {}).get("original_events") != ORIGINAL_EVENTS):
        raise ValueError("Prior original source summary drift")
    # The seven actual labels are imported as data from already-existing code,
    # not hardcoded from a researcher's recollection.
    from research_backtest.historic_exit_sixteen_tminus1_controls import GROUPS as ORIGINAL_GROUPS
    if len(ORIGINAL_GROUPS) != 8 or ORIGINAL_GROUPS[0] != "ALL_EVENTS":
        raise ValueError("Original seven research pattern definitions changed")
    rows = aggregate(p, s, pairs, tuple(ORIGINAL_GROUPS[1:]))
    if rows[0]["calendar_sensitive_n"] != EXPECTED_SENSITIVE_EVENTS or rows[0]["frozen_events_n"] != ORIGINAL_EVENTS:
        raise ValueError("Original overall calendar sensitivity drift")
    count_csv = csv_blob(rows)
    manifest = {
        "schema": SCHEMA, "research_only": True,
        "saturday_prior_artifact_id": SATURDAY_ARTIFACT_ID,
        "original_patterns_prior_artifact_id": PATTERN_ARTIFACT_ID,
        "saturday_zip_sha256": SATURDAY_ZIP_SHA,
        "seven_pattern_original_zip_sha256": PATTERN_ZIP_SHA,
        "frozen_source_original_event_count": ORIGINAL_EVENTS,
        "original_matched_pair_rows": EXPECTED_PAIR_ROWS,
        "calendar_sensitive_original_events": EXPECTED_SENSITIVE_EVENTS,
        "missing_candidate_T_anchors": EXPECTED_ANCHORS,
        "shifted_candidate_horizon_event_Ts": EXPECTED_SHIFTS,
        "pattern_groups": list(ORIGINAL_GROUPS),
        "pattern_counts_sha256": sha(count_csv),
        "pattern_counts_bytes": len(count_csv),
        "all_market_PIT_historic_calendar_verified": False,
        "issuer_PIT_and_corporate_actions_verified": False,
        "real_executable_orders_and_after_cost_net_profit_verified": False,
        "no_new_market_provider_http_calls": True,
        "no_source_prices_events_or_returns_republished": True,
        "single_source_risk_audit_not_an_out_of_sample_signal": True,
    }
    return {
        "seven_pattern_saturday_source_risk_AGGREGATE.csv": count_csv,
        "manifest.json": canonical(manifest),
        "quality_gate.json": canonical({
            "status": "STOP_REVIEW_REQUIRED", "source_errors": [],
            "calendar_is_provisional_not_verified_market_open": True,
            "profit_and_causal_pattern_efficacy_not_computed": True,
            "no_trading_authorization": True
        }),
    }

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--saturday-zip", required=True, type=Path)
    cli.add_argument("--pattern-zip", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    output = result(args.saturday_zip.read_bytes(), args.pattern_zip.read_bytes())
    if args.verify:
        for fname, content in output.items():
            path = args.out / fname
            if path.is_symlink() or not path.is_file() or path.read_bytes() != content:
                raise ValueError("Independent source replay differs: " + fname)
    else:
        args.out.mkdir(parents=True, exist_ok=False)
        for fname, content in output.items():
            (args.out / fname).write_bytes(content)
    rows = decode_csv(output["seven_pattern_saturday_source_risk_AGGREGATE.csv"])
    print(json.dumps({
        "status": "STOP_REVIEW_REQUIRED",
        "original_event_count": ORIGINAL_EVENTS,
        "calendar_sensitive_event_count": EXPECTED_SENSITIVE_EVENTS,
        "seven_group_source_risk": rows,
        "verified": args.verify,
        "actual_broker_trades": 0
    }, ensure_ascii=False, sort_keys=True))

if __name__ == "__main__":
    main()
