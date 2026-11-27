"""Source-only 2016 stock extension, isolated after the 2017-2019 source census.

No historical-PIT inference, security-type confirmation, trading, or repeated
2017-2026 GET. Must prove complete source attempts for the predecessor first.
Original source bytes and independent checkpoint remain PRIVATE and versioned.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re

from research_backtest import p0_finmind_free_year1_hourly_collector as base
from research_backtest import p0_finmind_free_historical_extension_2017_2019 as older

SCHEMA = "P0_FINMIND_FREE_2016_STOCK_SOURCE_PRIVATE_V1"
START = "2016-01-01"
END = "2016-12-31"
MAX_PER_RUN = 550


def prove_2017_19_complete(path: Path) -> dict:
    """Complete CODE SOURCE REQUEST census; NOT historical ordinary-share PIT."""
    state = older._load_single_state_archive(path, can_have_backup_manifest=True)
    codes = state.get("codes")
    completed = state.get("completed")
    if (state.get("schema") != older.SCHEMA or
            state.get("requested_start") != older.WINDOW_START or
            state.get("requested_end") != older.WINDOW_END or
            state.get("quality_gate") != "STOP_REVIEW_REQUIRED" or
            state.get("first_formal_all_market_backtest_enabled") is not False or
            not isinstance(codes, list) or
            len(codes) != 2176 or codes != sorted(set(codes)) or
            not all(re.fullmatch(r"[0-9]{4}", c) for c in codes) or
            not isinstance(completed, dict) or set(completed) != set(codes)):
        raise ValueError("2017-19 predecessor source requests incomplete or mismatched")
    counts = {"ORIGINAL_SOURCE_REPLAYED": 0, "SOURCE_REVIEW_REQUIRED": 0}
    for info in completed.values():
        st = info.get("state")
        if (st not in counts or not re.fullmatch(r"[a-f0-9]{64}",
                str(info.get("raw_response_sha256", ""))) or
                not re.fullmatch(r"[0-9]+", str(info.get("archive_run_id", "")))):
            raise ValueError("2017-19 predecessor source SHA/provenance is unverified")
        counts[st] += 1
    if state.get("candidate_code_list_sha256") != base.sha(base.canonical({"codes": codes})):
        raise ValueError("2017-19 predecessor roster SHA mismatch")
    return {
        "predecessor_source_only_completed_codes": len(codes),
        "source_price_replayed": counts["ORIGINAL_SOURCE_REPLAYED"],
        "source_review_required": counts["SOURCE_REVIEW_REQUIRED"],
        "full_historical_ordinary_pit_verified": False,
        "formal_market_backtest_allowed": False,
    }


@contextmanager
def stock_2016_window():
    saved = {name: getattr(base, name) for name in
             ("SCHEMA", "START", "YEAR1_START", "END")}
    try:
        base.SCHEMA = SCHEMA
        base.START = base.YEAR1_START = START
        base.END = END
        yield
    finally:
        for name, value in saved.items():
            setattr(base, name, value)


def validate_2016_resume(path: Path | None):
    if path is None:
        return
    state = older._load_single_state_archive(path, can_have_backup_manifest=True)
    if (state.get("schema") != SCHEMA or
            state.get("requested_start") != START or
            state.get("requested_end") != END or
            state.get("first_formal_all_market_backtest_enabled") is not False or
            state.get("quality_gate") != "STOP_REVIEW_REQUIRED"):
        raise ValueError("2016 stock resume is not the isolated 2016 checkpoint")


def collect(info_zip: Path, other_zip: Path, predecessor_state_zip: Path,
            out: Path, run_id: str, *, previous_state_zip: Path | None = None,
            max_calls: int = MAX_PER_RUN, token: str | None = None,
            **injected) -> dict:
    if type(max_calls) is not int or not 1 <= max_calls <= MAX_PER_RUN:
        raise ValueError("2016 stage max 550 stock GETs per run")
    evidence = prove_2017_19_complete(predecessor_state_zip)
    validate_2016_resume(previous_state_zip)
    t = os.getenv("FINMIND_API_TOKEN", "") if token is None else token
    if not t:
        raise ValueError("Registered FinMind token required")
    # Original 2017-19 and 2020-22 namespaces are never modified.
    if "quota_reader" not in injected:
        from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import get_quota_usage
        injected["quota_reader"] = get_quota_usage
    injected.setdefault("quota_reserve", 50)
    with stock_2016_window():
        summary = base.collect(info_zip, other_zip, previous_state_zip,
                               out, run_id, t, max_calls=max_calls, **injected)
    state = json.loads((out / "state" / "state.json").read_text(encoding="utf-8"))
    predecessor = older._load_single_state_archive(
        predecessor_state_zip, can_have_backup_manifest=True)
    if (state.get("schema") != SCHEMA or
            state.get("requested_start") != START or
            state.get("requested_end") != END or
            state.get("codes") != predecessor.get("codes") or
            state.get("quality_gate") != "STOP_REVIEW_REQUIRED"):
        raise ValueError("2016 source state or candidate roster mismatched")
    summary.update({
        "source_predecessor": evidence,
        "2016_source_only_not_formal_market_pit": True,
        "source_interval": [START, END],
        "licensed_provider_free_noncommercial_private_only": True,
    })
    (out / "qa" / "stock_2016_source_stage.json").write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return summary


def verify(out: Path) -> dict:
    with stock_2016_window():
        state = json.loads((out / "state" / "state.json").read_text(encoding="utf-8"))
        a = base.verify_batch(out / "batch")
        b = base.verify_checkpoint(out / "state")
    if (state.get("schema") != SCHEMA or
            state.get("requested_start") != START or
            state.get("requested_end") != END):
        raise ValueError("2016 source SHA state has incompatible interval")
    return {"source_2016_sha_replayed": True, "raw": a, "state": b,
            "historical_ordinary_issuer_day_pit_verified": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--info-zip", type=Path)
    p.add_argument("--other-zip", type=Path)
    p.add_argument("--predecessor-state-zip", type=Path)
    p.add_argument("--previous-state-zip", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--run-id", default="")
    p.add_argument("--max-calls", type=int, default=MAX_PER_RUN)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out), ensure_ascii=False, sort_keys=True))
    else:
        if not (a.info_zip and a.other_zip and a.predecessor_state_zip):
            p.error("2016 source requires original roster and FULL 2017-19 checkpoint")
        print(json.dumps(collect(a.info_zip, a.other_zip, a.predecessor_state_zip,
                                 a.out, a.run_id, previous_state_zip=a.previous_state_zip,
                                 max_calls=a.max_calls), ensure_ascii=False,
                         sort_keys=True))


if __name__ == "__main__":
    main()
