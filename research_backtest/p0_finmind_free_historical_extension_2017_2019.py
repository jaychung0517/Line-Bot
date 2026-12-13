"""Private bounded 2017-2019 FinMind Free stock price source pilot.

Exploratory SOURCE-ONLY extension preceding the SHA-archived 2020-2022
window. This is not an official ordinary-share PIT/corporate-rights or
TAIEX price gate and does NOT compute R or any investment return.

Isolated older-stock source collector is capped at 550 GETs per run; the
scheduled GitHub workflow and live shared-token counter may reduce it.
the owner must never restart the already completed 2020-2026 collectors.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import zipfile

from research_backtest import p0_finmind_free_year1_hourly_collector as base

WINDOW_START = "2017-01-01"
WINDOW_END = "2019-12-31"
SCHEMA = "P0_FINMIND_FREE_2017_2019_SOURCE_PILOT_PRIVATE_V1"
PARENT_SCHEMA = "P0_FINMIND_FREE_2020_2022_EXTENSION_PRIVATE_V1"
MAX_PILOT_REQUESTS = 550


def _load_single_state_archive(path: Path, *, can_have_backup_manifest: bool) -> dict:
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Corrupted source checkpoint ZIP")
        files = set(archive.namelist())
        allowed = {"state.json", "_backup_integrity.json"} if can_have_backup_manifest else {"state.json"}
        if "state.json" not in files or not files <= allowed:
            raise ValueError("Wrong source checkpoint members")
        state_bytes = archive.read("state.json")
        if "_backup_integrity.json" in files:
            manifest = json.loads(archive.read("_backup_integrity.json"))
            matches = [x for x in manifest["files"] if x["path"] == "state.json"]
            if len(matches) != 1 or matches[0]["sha256"] != hashlib.sha256(state_bytes).hexdigest():
                raise ValueError("Private Drive state member integrity mismatch")
        return json.loads(state_bytes)


def prove_2020_22_source_before_older_extension(path: Path) -> dict:
    """Strict source-provenance gate, separate from formal PIT acceptance."""
    obj = _load_single_state_archive(path, can_have_backup_manifest=True)
    if (obj.get("schema") != PARENT_SCHEMA or
            obj.get("requested_start") != "2020-01-01" or
            obj.get("requested_end") != "2022-12-31" or
            obj.get("quality_gate") != "STOP_REVIEW_REQUIRED"):
        raise ValueError("2020-2022 frozen provider/checkpoint identity mismatch")
    codes = obj.get("codes")
    completed = obj.get("completed")
    if (not isinstance(codes, list) or codes != sorted(set(codes)) or
            len(codes) != 2176 or not isinstance(completed, dict) or set(completed) != set(codes)):
        raise ValueError("Predecessor full source-code reply census missing")
    replayed = sum(x.get("state") == "ORIGINAL_SOURCE_REPLAYED" for x in completed.values())
    review = sum(x.get("state") == "SOURCE_REVIEW_REQUIRED" for x in completed.values())
    priced = sum(x.get("source_observed", {}).get("priced_valid_source_bars", 0) for x in completed.values())
    if replayed < 1900 or review != 2176 - replayed or priced < 1_000_000:
        raise ValueError("Predecessor source data quality insufficient for limited pilot")
    if obj.get("first_formal_all_market_backtest_enabled") is not False:
        raise ValueError("Cannot inherit a formal-backtest approval from candidate source")
    return {"predecessor_window": ["2020-01-01", "2022-12-31"],
            "replayed_codes": replayed, "review_codes": review,
            "priced_source_rows": priced, "source_pilot_allowed": True,
            "full_stock_PIT_accepted": False, "company_rights_accepted": False,
            "investment_backtest_allowed": False}


def verify_prior_new_window(path: Path | None) -> None:
    if path is None:
        return
    data = _load_single_state_archive(path, can_have_backup_manifest=False)
    if (data.get("schema") != SCHEMA or
            data.get("requested_start") != WINDOW_START or
            data.get("requested_end") != WINDOW_END):
        raise ValueError("2017-2019 pilot cannot reuse 2020-2026 source state")


@contextmanager
def historic_window():
    old = {k: getattr(base, k) for k in ("SCHEMA", "START", "YEAR1_START", "END")}
    try:
        base.SCHEMA = SCHEMA
        base.START = base.YEAR1_START = WINDOW_START
        base.END = WINDOW_END
        yield
    finally:
        for k, v in old.items():
            setattr(base, k, v)


def collect(info_zip: Path, other_zip: Path, predecessor_state_zip: Path,
            output: Path, run_id: str, *, previous_state_zip: Path | None = None,
            max_calls: int = 10, token: str | None = None,
            **injected) -> dict:
    if not isinstance(max_calls, int) or not 1 <= max_calls <= MAX_PILOT_REQUESTS:
        raise ValueError("2017-2019 source cannot exceed 550 GETs per run")
    evidence = prove_2020_22_source_before_older_extension(predecessor_state_zip)
    verify_prior_new_window(previous_state_zip)
    if not run_id:
        raise ValueError("Actual GitHub run ID required")
    t = os.getenv("FINMIND_API_TOKEN", "") if token is None else token
    if not t:
        raise ValueError("Registered FinMind token required; no anonymous bulk source")
    if "quota_reader" not in injected:
        from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import get_quota_usage
        injected["quota_reader"] = get_quota_usage
    injected.setdefault("quota_reserve", 50)
    with historic_window():
        result = base.collect(info_zip, other_zip, previous_state_zip, output,
                              run_id, t, max_calls=max_calls, **injected)
    state = json.loads((output / "state" / "state.json").read_text(encoding="utf-8"))
    if (state.get("schema") != SCHEMA or state.get("requested_start") != WINDOW_START
            or state.get("requested_end") != WINDOW_END or
            state.get("codes") != sorted(set(state.get("codes", [])))):
        raise ValueError("New 2017-2019 state interval/roster invalid")
    if state["codes"] != _load_single_state_archive(
            predecessor_state_zip, can_have_backup_manifest=True)["codes"]:
        raise ValueError("New historical roster disagrees with frozen predecessor")
    result.update({
        "window_start": WINDOW_START, "window_end": WINDOW_END,
        "predecessor_source_quality": evidence,
        "new_source_pilot_not_all_historic_ordinary_stocks": True,
        "not_a_formal_investment_result": True,
        "market_index_2017_2019_collected": False,
    })
    (output / "qa" / "2017_2019_source_pilot.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return result


def verify(output: Path) -> dict:
    with historic_window():
        state = json.loads((output / "state" / "state.json").read_text(encoding="utf-8"))
        valid_batch = base.verify_batch(output / "batch")
        valid_state = base.verify_checkpoint(output / "state")
    if (state.get("schema") != SCHEMA or state.get("requested_start") != WINDOW_START or
            state.get("requested_end") != WINDOW_END):
        raise ValueError("Wrong pilot interval/source identity")
    return {"source_sha_verified": True, "batch": valid_batch,
            "state": valid_state, "formal_market_PIT_accepted": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--info-zip", type=Path)
    parser.add_argument("--other-zip", type=Path)
    parser.add_argument("--predecessor-state-zip", type=Path)
    parser.add_argument("--previous-state-zip", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--max-calls", type=int, default=550)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(args.out), ensure_ascii=False, sort_keys=True))
    else:
        if not args.info_zip or not args.other_zip or not args.predecessor_state_zip:
            parser.error("SHA-pinned roster and 2020-22 provenance inputs required")
        print(json.dumps(collect(
            args.info_zip, args.other_zip, args.predecessor_state_zip,
            args.out, args.run_id, previous_state_zip=args.previous_state_zip,
            max_calls=args.max_calls), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
