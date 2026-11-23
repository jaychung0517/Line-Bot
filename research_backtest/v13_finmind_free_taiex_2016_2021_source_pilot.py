"""Private 2016-01 through 2021-08 TAIEX PRICE 13:30 source pilot.

This fills dates BEFORE the existing 2021-09–2026-11 FinMind 5s
checkpoint, not overlapping or modifying it. Source dataset:
TaiwanVariousIndicators5Seconds (Free). Does not scrape TWSE pages.
Each run <=125 candidate trading dates and shared token quota is
checked live by the previously-tested collector before every block.
This is NOT official TAIEX full-history source acceptance.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
from pathlib import Path

from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as base

SCHEMA = "TAIEX_SPOT_FINMIND_FREE_5S_201601_202108_PRIVATE_CANDIDATE_V1"
START = "2016-01-01"
END = "2021-08-31"
PILOT_DATES = (
    "2016-01-04", "2017-01-03", "2018-01-02",
    "2019-01-02", "2020-01-02", "2021-01-04",
)
MAX_PILOT_GETS_PER_RUN = 125


@contextmanager
def isolated_earlier_index_window():
    saved = {name: getattr(base, name) for name in (
        "SCHEMA", "START", "END", "PILOT_DATES", "MAX_CALLS", "QUOTA_SAFETY_BUFFER")}
    try:
        base.SCHEMA = SCHEMA
        base.START = START
        base.END = END
        base.PILOT_DATES = PILOT_DATES
        base.MAX_CALLS = MAX_PILOT_GETS_PER_RUN
        base.QUOTA_SAFETY_BUFFER = 100
        yield
    finally:
        for k, v in saved.items():
            setattr(base, k, v)


def collect(calendar_zip: Path, prior_zip: Path | None, out: Path, run_id: str,
            *, max_calls: int = MAX_PILOT_GETS_PER_RUN, **injected):
    if not isinstance(max_calls, int) or not 1 <= max_calls <= MAX_PILOT_GETS_PER_RUN:
        raise ValueError("Market candidate pilot max 125 GETs per run")
    with isolated_earlier_index_window():
        days = base.calendar_from_verified_zip(calendar_zip)
        state = base.prior_state(prior_zip, days)
        pilot = not state["pilot_verified"]
        result = base.collect(
            calendar_zip, prior_zip, out, run_id,
            pilot=pilot, max_calls=max_calls, **injected)
    result.update({
        "source_only_not_a_strategy": True,
        "source_window": [START, END],
        "index_is_spot_price_not_total_return": True,
        "official_full_history_PIT_accepted": False,
        "can_use_for_formal_market_ema": False,
    })
    (out / "qa" / "older_market_source_contract.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return result


def verify(out: Path) -> dict:
    with isolated_earlier_index_window():
        result = base.verify(out)
        state = json.loads((out / "state" / "state.json").read_text())
    if state.get("schema") != SCHEMA or state.get("start") != START or state.get("end") != END:
        raise ValueError("Wrong earlier-market source checkpoint")
    result["formal_market_ema_allowed"] = False
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar-zip", type=Path)
    parser.add_argument("--previous-state-zip", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--max-calls", type=int, default=125)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(args.out), ensure_ascii=False, sort_keys=True))
    else:
        if not args.calendar_zip:
            parser.error("SHA-verified historical trading calendar required")
        print(json.dumps(collect(args.calendar_zip, args.previous_state_zip, args.out,
                                 args.run_id, max_calls=args.max_calls),
                         ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
