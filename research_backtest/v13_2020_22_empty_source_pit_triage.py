"""Offline source-only triage for the completed 2020–22 FinMind candidate census.

Compare two OWNER-PRIVATE, SHA-attested source checkpoints:
2020-01-01..2022-12-31 and 2023-01-01..2026-11-13.
Never mistake empty historical API responses for failed GETs, delistings,
or absence of an ordinary issuer on a particular historical date.
No network requests, source mutations, trade/PnL, or secret access.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import zipfile

WINDOWS = (
    ("P0_FINMIND_FREE_2020_2022_EXTENSION_PRIVATE_V1", "2020-01-01", "2022-12-31"),
    ("P0_FINMIND_FREE_YEAR1_FULL_MARKET_CANDIDATES_BATCH_STATE_V1", "2023-01-01", "2026-11-13"),
)
REVIEW = "SOURCE_REVIEW_REQUIRED"
REPLAYED = "ORIGINAL_SOURCE_REPLAYED"
ORDINARY_GATE = "STOP_REVIEW_REQUIRED"
REVIEW_BOTH = "BOTH_WINDOWS_EMPTY_NEEDS_HISTORIC_IDENTITY_AND_ALTERNATE_SOURCE"
REVIEW_LATER = "LATER_WINDOW_HAS_PRICE_HISTORIC_LISTING_DATE_UNKNOWN"
EXPECTED_ROSTER = 2176


def sha(buf: bytes) -> str:
    return hashlib.sha256(buf).hexdigest()


def load_owner_drive_checkpoint(path: Path, expected_window: tuple, *, roster_count: int = EXPECTED_ROSTER) -> tuple[dict, str]:
    if not path.is_file() or path.stat().st_size > 20_000_000:
        raise ValueError("Missing/oversized owner-private checkpoint")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if sorted(names) != ["_backup_integrity.json", "state.json"] or z.testzip() is not None:
            raise ValueError("Expected exact owner-private state ZIP with Drive integrity manifest")
        state_bytes = z.read("state.json")
        manifest = json.loads(z.read("_backup_integrity.json"))
        matches = [x for x in manifest.get("files", []) if x.get("path") == "state.json"]
        if (len(matches) != 1 or matches[0].get("bytes") != len(state_bytes)
                or matches[0].get("sha256") != sha(state_bytes)):
            raise ValueError("Owner Drive manifest SHA256/length mismatch")
    state = json.loads(state_bytes)
    schema, start, end = expected_window
    if (state.get("schema") != schema or state.get("requested_start") != start
            or state.get("requested_end") != end
            or state.get("quality_gate") != ORDINARY_GATE
            or state.get("first_formal_all_market_backtest_enabled") is not False
            or state.get("full_company_actions_verified") is not False
            or state.get("full_historical_ordinary_issuer_day_coverage") is not False):
        raise ValueError("Source window/identity or PIT acceptance mismatch")
    codes = state.get("codes")
    completed = state.get("completed")
    if (not isinstance(codes, list) or codes != sorted(set(codes))
            or len(codes) != roster_count or
            any(not isinstance(c, str) or not re.fullmatch(r"\d{4}", c) for c in codes)
            or not isinstance(completed, dict) or set(completed) != set(codes)):
        raise ValueError("Expected fully attempted immutable candidate census")
    for code, record in completed.items():
        state_label = record.get("state")
        observed = record.get("source_observed", {})
        if state_label not in (REVIEW, REPLAYED):
            raise ValueError("Unexpected source review status in checkpoint")
        if (not re.fullmatch("[0-9a-f]{64}",str(record.get("raw_response_sha256","")))
                or not record.get("archive_run_id")):
            raise ValueError("Original source response SHA/run provenance missing")
        bars = observed.get("priced_valid_source_bars")
        rows = observed.get("source_rows")
        if (type(bars) is not int or type(rows) is not int or bars < 0 or rows < bars
                or (state_label == REPLAYED and bars == 0)):
            raise ValueError("Contradictory original OHLCV quality state")
        if state_label == REVIEW and bars != 0:
            raise ValueError("Reviewed records cannot silently have valid prices")
    return state, sha(state_bytes)


def triage(older_path: Path, newer_path: Path, *, roster_count: int = EXPECTED_ROSTER) -> tuple[dict, list[dict]]:
    a, sha_a = load_owner_drive_checkpoint(older_path, WINDOWS[0], roster_count=roster_count)
    b, sha_b = load_owner_drive_checkpoint(newer_path, WINDOWS[1], roster_count=roster_count)
    if a["codes"] != b["codes"] or a.get("source_provenance") != b.get("source_provenance"):
        raise ValueError("Different seed roster/provenance cannot be compared")
    source_rows = sum(x["source_observed"]["source_rows"] for x in a["completed"].values())
    priced_rows = sum(x["source_observed"]["priced_valid_source_bars"] for x in a["completed"].values())
    if source_rows < priced_rows:
        raise ValueError("Historical OHLCV source counts inconsistent")
    reviews = []
    years = Counter()
    for code in a["codes"]:
        old = a["completed"][code]
        recent = b["completed"][code]
        if old["state"] != REVIEW:
            continue
        x = old["source_observed"]
        if (x["source_rows"] != 0 or x["priced_valid_source_bars"] != 0
                or x.get("first_observed_date") is not None):
            # Do NOT assume all review statuses represent valid zero-row responses.
            raise ValueError("2020–22 empty-response audit expects strictly zero-row evidence")
        newer_obs = recent["source_observed"]
        if recent["state"] == REPLAYED:
            first = newer_obs.get("first_observed_date")
            if (not isinstance(first, str) or first < "2023-01-01" or first > "2026-11-13"):
                raise ValueError("Later-period price dates contradict their source window")
            category = REVIEW_LATER
            years[first[:4]] += 1
        else:
            first = None
            category = REVIEW_BOTH
            if newer_obs.get("priced_valid_source_bars") != 0:
                raise ValueError("Newer review has conflicting priced bars")
        reviews.append({
            "code": code,
            "2020_2022_source_response_state": old["state"],
            "2020_2022_source_rows": 0,
            "2023_2026_source_response_state": recent["state"],
            "2023_2026_first_price_date_candidate": first or "",
            "2023_2026_price_bars_candidate": int(newer_obs["priced_valid_source_bars"]),
            "triage": category,
            "official_listing_date_verified": False,
            "historic_ordinary_share_PIT_verified": False,
            "corporate_rights_verified": False,
            "repeat_existing_2020_2022_GET_required": False,
        })
    report = {
        "schema": "V13_2020_2022_EMPTY_SOURCE_CENSUS_PIT_TRIAGE_V1",
        "2020_2022_state_json_sha256": sha_a,
        "2023_2026_state_json_sha256": sha_b,
        "candidate_codes": len(a["codes"]),
        "fully_replied_2020_2022": len(a["completed"]),
        "2020_2022_codes_with_priced_source": len(a["codes"]) - len(reviews),
        "2020_2022_zero_source_row_codes": len(reviews),
        "2020_2022_valid_price_candidate_rows": priced_rows,
        "2020_2022_all_source_rows": source_rows,
        "zero_response_recent_price_detected": sum(r["triage"] == REVIEW_LATER for r in reviews),
        "zero_response_both_periods": sum(r["triage"] == REVIEW_BOTH for r in reviews),
        "later_first_observed_price_year_count": dict(sorted(years.items())),
        "next_action": (
            "Verify year-specific TWSE/TPEx official issuer lists, listing/delisting dates "
            "and allowed alternate price source for unresolved dates. Do not refetch every 2020-22 code."
        ),
        "first_formal_all_market_backtest_enabled": False,
        "official_issuer_day_PIT_accepted": False,
        "company_actions_PIT_accepted": False,
        "TAIEX_official_full_history_PIT_accepted": False,
        "realized_or_modeled_net_pct_calculated": False,
        "not_a_missing_download_backlog": True,
    }
    return report, reviews


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--2020-22-state", type=Path, required=True)
    p.add_argument("--2023-26-state", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError("Refuse to overwrite old private quality audit")
    report, rows = triage(getattr(args, "2020_22_state"), getattr(args, "2023_26_state"))
    args.out.mkdir(parents=True)
    (args.out / "historic_2020_22_triage_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (args.out / "historic_2020_22_zero_source_codes_PRIVATE.csv").open(
            "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
