"""Replay the nine frozen T-1 labels from SHA-pinned offline inputs.

Each stock file contains one ticker's original FinMind response JSON.
The independently pinned study JSON supplies sessions, event keys and hashes.
A verified archive or response is provenance evidence, not PIT acceptance.
"""
from __future__ import annotations

import argparse
import csv
from io import StringIO
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from research_backtest.v13_open_feature_registry import (
    FEATURE_SET_VERSION, STOCK_NEW, stock_features_pre_t,
)


def read_verified(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return data


def session_index(sessions: list[str]) -> dict[str, int]:
    if not sessions or sessions != sorted(set(sessions)):
        raise ValueError("Sessions must be nonempty, unique and chronological")
    if any(date.fromisoformat(day).isoformat() != day for day in sessions):
        raise ValueError("Canonical ISO session dates required")
    return {day: i for i, day in enumerate(sessions)}


def load_bars(originals: Path, code: str, expected: str, source_format: str) -> list[dict]:
    if source_format == "phase1_csv":
        data = read_verified(originals / f"{code}.csv", expected)
        return [
            {"date": row["date"], "stock_id": row["stock_id"], "open": row["open"],
             "max": row["high"], "min": row["low"], "close": row["close"],
             "Trading_Volume": row["volume_shares"], "Trading_money": row["turnover_twd"]}
            for row in csv.DictReader(StringIO(data.decode("utf-8")))
        ]
    raw = json.loads(read_verified(originals / f"{code}.json", expected))
    if raw.get("status") != 200 or not isinstance(raw.get("data"), list):
        raise ValueError(f"Invalid source response: {code}")
    return raw["data"]


def replay(study_path: Path, study_sha: str, originals: Path) -> dict:
    """Read pinned inputs and preserve one result per unique code/T event.

    Study JSON requires sessions, events ([code, date] pairs) and stock_sha256
    (code -> SHA for each file). Set stock_format=phase1_csv for normalized
    Phase 1 CSV inputs. Optional taiex maps session to spot close
    and requires taiex_kind explicitly identifying the TAIEX price series.
    """
    study = json.loads(read_verified(study_path, study_sha))
    source_format = study.get("stock_format", "finmind_json")
    if source_format not in ("finmind_json", "phase1_csv"):
        raise ValueError("Unknown stock source format")
    calendar = session_index(study["sessions"])
    benchmark = study.get("taiex")
    if benchmark is not None and study.get("taiex_kind") not in (
        "TWSE_TAIEX_SPOT_PRICE_CANDIDATE", "TWSE_TAIEX_SPOT_PRICE_OGD11755"
    ):
        raise ValueError("TAIEX price index provenance required")
    by_code = defaultdict(list)
    seen = set()
    for code, day in study["events"]:
        if not re.fullmatch(r"[0-9]{4}", code) or day not in calendar:
            raise ValueError("Invalid event code or session")
        if (code, day) in seen:
            raise ValueError("Duplicate code/session event")
        seen.add((code, day))
        by_code[code].append(day)

    rows = []
    counts = {spec.feature_id: Counter() for spec in STOCK_NEW}
    states = Counter()
    pinned = study["stock_sha256"]
    for code, days in sorted(by_code.items()):
        raw_sha = pinned.get(code)
        bars = []
        if raw_sha is not None:
            bars = load_bars(originals, code, raw_sha, source_format)
            bars.sort(key=lambda bar: bar["date"])
            if any(bar.get("stock_id") != code or bar["date"] not in calendar
                   for bar in bars):
                raise ValueError(f"Stock or session mismatch: {code}")
        dates = {bar["date"] for bar in bars}
        if len(dates) != len(bars):
            raise ValueError(f"Duplicate OHLCV date: {code}")
        # The registry needs only the date of T. A missing T price cannot
        # supply any lookahead or erase otherwise known T-1 labels.
        aligned = sorted(bars + [{"date": day} for day in days if day not in dates],
                         key=lambda bar: bar["date"])
        indices = {bar["date"]: i for i, bar in enumerate(aligned)}
        for day in sorted(days):
            result = stock_features_pre_t(
                aligned, indices[day], calendar, taiex_price_tminus1=benchmark,
            )
            state = result["state"] if raw_sha else "UNKNOWN_NO_PINNED_SOURCE"
            states[state] += 1
            for name, value in result["labels"].items():
                counts[name]["unknown" if value is None else str(value).lower()] += 1
            rows.append({
                "code": code, "signal_date": day, "source_sha256": raw_sha,
                "asof_date": result["asof_date"], "state": state,
                "labels": result["labels"],
            })
    return {
        "feature_version": FEATURE_SET_VERSION,
        "study_sha256": study_sha,
        "stock_format": source_format,
        "formal_research_accepted": False,
        "event_count": len(rows),
        "states": dict(states),
        "feature_counts": {
            key: {name: count[name] for name in ("true", "false", "unknown")}
            for key, count in counts.items()
        },
        "events": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--study-sha256", required=True)
    parser.add_argument("--originals", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = replay(args.study, args.study_sha256, args.originals)
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(result, output, separators=(",", ":"))
        output.write("\n")


if __name__ == "__main__":
    main()
