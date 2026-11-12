"""Bounded REAL historic exit-code OHLCV source coverage, private/noncommercial.

Consumes ONLY the prior immutable 16-episode cohort artifact. Never infers
ordinary-stock eligibility, historical issuer identity, PnL or executable fills.
No all-market price endpoint, no credentials, no actions or return fitting.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from research_backtest.phase1 import (
    BAR_FIELDS, EVENT_FIELDS, normalize_bars, event_rows, write_csv,
)
from research_backtest.historic_exit_cohort_selector import (
    ARCHIVE_SHA256 as CROSSWALK_SHA, SEED, canonical_json,
    digest, request_window, strict_day,
)

COHORT_ARCHIVE_SHA = "2dffe977edbf50e1fd172a70ba39f871d4dc5ac88cc6970f29fc73d3fdbe6b93"
COHORT_SHA = "d2c4edbb1e2fd3d8b11da8706c299e6ec31122aea06c8d3a23705a5f382a3211"
COHORT_RUN = 43203857762
COHORT_ARTIFACT = 13936187268
SOURCE_RIGHTS = "FinMind Free PRIVATE NONCOMMERCIAL per-code ONLY"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_SOURCE_ROWS = 6000
MIN_WARMUP = 500
SOURCE_STATE = "HISTORIC_EXIT_SIXTEEN_REAL_PRICE_COVERAGE_ONLY"
UNVERIFIED = (
    "historic_issuer_identity_pit", "ordinary_share_security_class",
    "historic_venue_and_listing_sessions", "capital_actions_and_adjusted_returns",
    "actual_executable_t_plus_1_fills", "full_market_2006_2025_profitability",
)
API = "https://api.finmindtrade.com/api/v4/data"


class ProviderBlocked(Exception):
    """403/429 or ambiguous access terms: stop entire cohort; no bypass."""


def verified_cohort_zip(blob: bytes, *, expected_sha=COHORT_ARCHIVE_SHA,
                        expected_cohort_sha=COHORT_SHA):
    if not blob or len(blob) > 100_000 or digest(blob) != expected_sha:
        raise ValueError("Frozen sixteen-episode ZIP bytes SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        infos = z.infolist()
        names = [i.filename for i in infos if not i.is_dir()]
        allowed = {"cohort.json", "manifest.json", "quality_gate.json"}
        if len(names) != 3 or set(names) != allowed or any(
            i.is_dir() or ((i.external_attr >> 16) & 0o170000) == 0o120000
            for i in infos
        ):
            raise ValueError("Unexpected cohort artifact members or symlinks")
        parts = {n: z.read(n) for n in allowed}  # CRC checked by ZipFile.read
    manifest, gate = json.loads(parts["manifest.json"]), json.loads(parts["quality_gate.json"])
    rows = json.loads(parts["cohort.json"])
    if (manifest.get("selection_protocol") != SEED
        or manifest.get("selected_n") != 16 or manifest.get("source_candidate_rows_n") != 262
        or manifest.get("original_artifact_zip_sha256") != CROSSWALK_SHA
        or manifest.get("cohort_file_sha256") != expected_cohort_sha
        or manifest.get("cohort_file_sha256") != digest(parts["cohort.json"])
        or manifest.get("cohort_file_bytes") != len(parts["cohort.json"])
        or manifest.get("quality_status") != "STOP_REVIEW_REQUIRED"
        or manifest.get("provider_price_calls_made") != 0
        or manifest.get("uses_returns_or_volume_to_select") is not False
        or gate.get("status") != "STOP_REVIEW_REQUIRED" or gate.get("errors") != []
        or gate.get("preregistered_selection_reproducible") is not True
        or gate.get("sample_is_verified_common_stock_or_pit_universe") is not False
        or gate.get("new_market_data_fetched") is not False):
        raise ValueError("Frozen cohort manifest/gate/selected bytes are unverified")
    if not isinstance(rows, list) or len(rows) != 16:
        raise ValueError("Expected exactly sixteen previously registered episodes")
    if len({(r["stock_id"], r["retrospective_exit_date"]) for r in rows}) != 16:
        raise ValueError("Duplicate code/date episode")
    for r in rows:
        code = r["stock_id"]
        exit_day = strict_day(r["retrospective_exit_date"])
        if (not isinstance(code, str) or len(code) != 4 or not code.isascii()
            or not code.isdecimal() or code.startswith(("00", "91"))
            or not 2006 <= exit_day.year <= 2025
            or (r["request_start"], r["request_end"]) != request_window(exit_day)
            or r.get("issuer_identity") != "NOT_VERIFIED"
            or r.get("ordinary_share") != "NOT_VERIFIED"
            or r.get("historic_venue_and_session_pit") != "NOT_VERIFIED"
            or r.get("corporate_actions_and_adjusted_returns") != "NOT_VERIFIED"):
            raise ValueError("Cohort code/date/window/external quality gate changed")
    return rows, {"source_zip_sha256": digest(blob),
                  "cohort_sha256": digest(parts["cohort.json"]),
                  "selection_manifest_sha256": digest(parts["manifest.json"]),
                  "selection_gate_sha256": digest(parts["quality_gate.json"])}


def provider_price(code: str, start: str, end: str, *, sleep_fn=time.sleep):
    """Exactly one FINMIND FREE per-code URL. No token or bulk endpoint.

    Retry up to 2 transient server/network failures; never retry 403/429 or
    an ambiguous provider status/terms response.
    """
    query = urllib.parse.urlencode({
        "dataset": "TaiwanStockPrice", "data_id": code,
        "start_date": start, "end_date": end,
    })
    request = urllib.request.Request(
        API + "?" + query, headers={"User-Agent": "TWVolumeHistoricExitPilot/1"}
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ProviderBlocked("Excessive or unauthorized source response")
            try:
                response_data = json.loads(raw)
            except (ValueError, UnicodeDecodeError) as exc:
                raise ProviderBlocked("Provider response not parseable; stop on ambiguous rights") from exc
            if (not isinstance(response_data, dict)
                or str(response_data.get("status")) != "200"
                or not isinstance(response_data.get("data"), list)):
                raise ProviderBlocked("Provider authorization/schema/status ambiguous")
            return response_data["data"]
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429, 401, 402, 400):
                raise ProviderBlocked("Provider disallowed/rate limited data access") from exc
            if exc.code not in (500, 502, 503, 504) or attempt == 1:
                raise RuntimeError("Provider HTTP/network request failed") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 1:
                raise RuntimeError("Provider timed out or unreachable") from exc
        if attempt == 0:
            sleep_fn(2)
    raise RuntimeError("Finite retries exhausted")


def canonical_source(rows) -> bytes:
    if not isinstance(rows, list) or len(rows) > MAX_SOURCE_ROWS:
        raise ValueError("Provider returned non-list or excessive source rows")
    binary = (json.dumps(rows, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")) + "\n").encode("utf-8")
    if len(binary) > MAX_RESPONSE_BYTES:
        raise ValueError("Provider canonical source too large")
    return binary


def csv_bytes(fields, rows):
    file = io.StringIO(newline="")
    writer = csv.DictWriter(file, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return file.getvalue().encode("utf-8")


def build_inventory(cohort_zip: bytes, out: Path, *, fetch_fn=provider_price,
                    sleep_fn=time.sleep):
    plan, source_proof = verified_cohort_zip(cohort_zip)
    out.mkdir(parents=True, exist_ok=False)
    # Original pre-outcome cohort bytes/hashes preserved BEFORE any HTTP requests.
    (out / "frozen_cohort.json").write_bytes(canonical_json(plan))
    quality = []
    blocked = False
    for r in plan:
        code, start, end = r["stock_id"], r["request_start"], r["request_end"]
        entry = {
            "stock_id": code, "retrospective_exit_date": r["retrospective_exit_date"],
            "source_alignment": r["source_alignment"], "stratum": r["stratum"],
            "request_start": start, "request_end": end,
            "raw_rows": 0, "valid_bars": 0, "invalid_bars": {},
            "events_red_2x_after_500_bars": 0,
            "prior_60_observed_bars": False, "prior_252_observed_bars": False,
            "prior_500_observed_bars": False,
            "provider_source": None, "normalized_price": None, "derived_events": None,
            "identity_venue_actions_and_fills_verified": False,
        }
        if blocked:
            entry["status"] = "NOT_REQUESTED_PROVIDER_BLOCKED"
            quality.append(entry)
            continue
        try:
            raw = fetch_fn(code, start, end)
            raw_binary = canonical_source(raw)
            stem = f"{code}_{r['retrospective_exit_date']}"
            name = f"private_provider/{stem}_price.json"
            (out / "private_provider").mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(raw_binary)
            entry["provider_source"] = {"path": name,
                                        "sha256": digest(raw_binary),
                                        "bytes": len(raw_binary)}
            entry["raw_rows"] = len(raw)
            bars, errors = normalize_bars(raw, code)
            entry["invalid_bars"] = dict(errors)
            if bars and (bars[0]["date"] < start or bars[-1]["date"] > end):
                raise ValueError("Provider source exceeds frozen pre-exit date window")
            entry["valid_bars"] = len(bars)
            for count, key in ((60, "prior_60_observed_bars"),
                               (252, "prior_252_observed_bars"),
                               (500, "prior_500_observed_bars")):
                entry[key] = len(bars) > count
            if bars:
                outpath = out / "normalized" / f"{stem}.csv"
                file_hash = write_csv(outpath, BAR_FIELDS, bars)
                entry["normalized_price"] = {"path": f"normalized/{stem}.csv",
                                             "sha256": file_hash,
                                             "bytes": outpath.stat().st_size}
            events = event_rows(bars, min_history=MIN_WARMUP, action_dates=None)
            if events:
                outpath = out / "derived_events" / f"{stem}.csv"
                file_hash = write_csv(outpath, EVENT_FIELDS, events)
                entry["derived_events"] = {"path": f"derived_events/{stem}.csv",
                                           "sha256": file_hash,
                                           "bytes": outpath.stat().st_size}
            entry["events_red_2x_after_500_bars"] = len(events)
            entry["status"] = (
                "NO_PROVIDER_ROWS" if not raw else
                "NO_VALID_BARS" if not bars else
                "INSUFFICIENT_500_OBSERVED_BARS" if len(bars) <= MIN_WARMUP else
                "VALID_HISTORY_WITH_EVENTS" if events else
                "VALID_HISTORY_NO_EVENTS"
            )
        except ProviderBlocked as exc:
            entry["status"] = "PROVIDER_BLOCKED_STOP_ALL"
            entry["error_type"] = type(exc).__name__
            blocked = True
        except (RuntimeError, ValueError, OSError, TypeError, KeyError,
                IndexError, OverflowError) as exc:
            entry["status"] = "SOURCE_ERROR_REVIEW"
            entry["error_type"] = type(exc).__name__
            entry["error_message"] = str(exc)[:140]
        quality.append(entry)
        if not blocked:
            sleep_fn(1)
    status_counts = {}
    for rec in quality:
        key = rec["status"]
        status_counts[key] = status_counts.get(key, 0) + 1
    summary = {
        "episodes_frozen": 16, "episodes_reported": len(quality),
        "price_requests_issued": sum(r["status"] not in ("NOT_REQUESTED_PROVIDER_BLOCKED",)
                                     for r in quality),
        "total_source_rows": sum(r["raw_rows"] for r in quality),
        "valid_price_bars": sum(r["valid_bars"] for r in quality),
        "red_2x_signal_days_after_500_bars": sum(r["events_red_2x_after_500_bars"] for r in quality),
        "with_prior_500_observed_bars": sum(r["prior_500_observed_bars"] for r in quality),
        "source_status_counts": dict(sorted(status_counts.items())),
        "provider_blocked": blocked,
    }
    manifest = {
        "schema_version": 1, "state": SOURCE_STATE,
        "source_rights": SOURCE_RIGHTS, "provider_dataset": "TaiwanStockPrice",
        "cohort_run": COHORT_RUN, "cohort_artifact": COHORT_ARTIFACT,
        "cohort_proof": source_proof,
        "selection_not_chosen_by_price_or_returns": True,
        "source_is_private_noncommercial": True,
        "exit_dates_not_point_in_time_trading_signals": True,
        "min_history": MIN_WARMUP,
        "quality": quality, "summary": summary,
        **{flag: False for flag in UNVERIFIED},
    }
    (out / "manifest.json").write_bytes(canonical_json(manifest))
    return manifest


def verify(out: Path, cohort_zip: bytes):
    """Independently reparse ALL stored provider rows, bars, event rows and hashes."""
    errors = []
    try:
        plan, source_proof = verified_cohort_zip(cohort_zip)
        manifest = json.loads((out / "manifest.json").read_bytes())
        if ((out / "frozen_cohort.json").read_bytes() != canonical_json(plan)
            or manifest.get("state") != SOURCE_STATE
            or manifest.get("cohort_proof") != source_proof
            or manifest.get("source_rights") != SOURCE_RIGHTS
            or manifest.get("min_history") != MIN_WARMUP
            or manifest.get("selection_not_chosen_by_price_or_returns") is not True
            or any(manifest.get(x) is not False for x in UNVERIFIED)):
            errors.append("Cohort freeze or source licensing/gates changed")
        quality = manifest.get("quality")
        if not isinstance(quality, list) or len(quality) != 16:
            raise ValueError("Missing full denominator of 16 episodes")
        total_raw = total_bars = total_events = warm = requested = 0
        statuses = {}
        blocked_seen = False
        for entry, registered in zip(quality, plan):
            code, exit_day = registered["stock_id"], registered["retrospective_exit_date"]
            stem = f"{code}_{exit_day}"
            for key, value in (
                ("stock_id", code), ("retrospective_exit_date", exit_day),
                ("source_alignment", registered["source_alignment"]),
                ("stratum", registered["stratum"]),
                ("request_start", registered["request_start"]),
                ("request_end", registered["request_end"]),
                ("identity_venue_actions_and_fills_verified", False),
            ):
                if entry.get(key) != value:
                    errors.append(f"{stem} frozen request or PIT evidence differs: {key}")
            state = entry.get("status")
            statuses[state] = statuses.get(state, 0) + 1
            if state == "NOT_REQUESTED_PROVIDER_BLOCKED":
                if not blocked_seen or entry.get("provider_source") is not None:
                    errors.append(f"{stem} unsupported skipped state")
                continue
            requested += 1
            if state == "PROVIDER_BLOCKED_STOP_ALL":
                blocked_seen = True
            source = entry.get("provider_source")
            if source is None:
                if state not in ("PROVIDER_BLOCKED_STOP_ALL", "SOURCE_ERROR_REVIEW"):
                    errors.append(f"{stem} missing source unexpectedly")
                if any(entry.get(k) for k in ("normalized_price", "derived_events")):
                    errors.append(f"{stem} derived file without original source")
                continue
            path = f"private_provider/{stem}_price.json"
            if source.get("path") != path:
                raise ValueError(f"{stem} source path substituted")
            rawpath = out / path
            if rawpath.is_symlink() or not rawpath.is_file():
                raise ValueError(f"{stem} provider raw source missing or symlinked")
            blob = rawpath.read_bytes()
            if digest(blob) != source.get("sha256") or len(blob) != source.get("bytes"):
                raise ValueError(f"{stem} original source bytes SHA mismatch")
            provider_rows = json.loads(blob)
            if canonical_source(provider_rows) != blob:
                raise ValueError(f"{stem} original source not canonical")
            bars, bad = normalize_bars(provider_rows, code)
            if bars and (bars[0]["date"] < registered["request_start"]
                         or bars[-1]["date"] > registered["request_end"]):
                raise ValueError(f"{stem} provider bars outside frozen period")
            events = event_rows(bars, min_history=MIN_WARMUP, action_dates=None)
            if (entry.get("raw_rows") != len(provider_rows)
                or entry.get("valid_bars") != len(bars)
                or entry.get("invalid_bars") != dict(bad)
                or entry.get("events_red_2x_after_500_bars") != len(events)):
                raise ValueError(f"{stem} source counts/events do not replay")
            for key, count in (("prior_60_observed_bars", 60),
                               ("prior_252_observed_bars", 252),
                               ("prior_500_observed_bars", 500)):
                if entry.get(key) != (len(bars) > count):
                    raise ValueError(f"{stem} historical warmup coverage changed")
            for key, rows, fields, rel in (
                ("normalized_price", bars, BAR_FIELDS, f"normalized/{stem}.csv"),
                ("derived_events", events, EVENT_FIELDS, f"derived_events/{stem}.csv"),
            ):
                item = entry.get(key)
                if not rows:
                    if item is not None:
                        raise ValueError(f"{stem} empty derived file unexpectedly listed")
                    continue
                if not isinstance(item, dict) or item.get("path") != rel:
                    raise ValueError(f"{stem} derived file omitted/substituted")
                file = out / rel
                if (file.is_symlink() or not file.is_file()
                    or file.read_bytes() != csv_bytes(fields, rows)
                    or digest(file.read_bytes()) != item.get("sha256")
                    or len(file.read_bytes()) != item.get("bytes")):
                    raise ValueError(f"{stem} derived price/event replay differs")
            derived_state = (
                "NO_PROVIDER_ROWS" if not provider_rows else
                "NO_VALID_BARS" if not bars else
                "INSUFFICIENT_500_OBSERVED_BARS" if len(bars) <= MIN_WARMUP else
                "VALID_HISTORY_WITH_EVENTS" if events else
                "VALID_HISTORY_NO_EVENTS"
            )
            if state != derived_state:
                errors.append(f"{stem} source status differs from replay")
            total_raw += len(provider_rows)
            total_bars += len(bars)
            total_events += len(events)
            warm += len(bars) > MIN_WARMUP
        summary = manifest.get("summary", {})
        expected_summary = {
            "episodes_frozen": 16, "episodes_reported": 16,
            "price_requests_issued": requested, "total_source_rows": total_raw,
            "valid_price_bars": total_bars,
            "red_2x_signal_days_after_500_bars": total_events,
            "with_prior_500_observed_bars": warm,
            "source_status_counts": dict(sorted(statuses.items())),
            "provider_blocked": blocked_seen,
        }
        for name, count in expected_summary.items():
            if summary.get(name) != count:
                errors.append("Source summary differs: " + name)
        if blocked_seen and not any(q.get("status") == "PROVIDER_BLOCKED_STOP_ALL"
                                    for q in quality):
            errors.append("Blocked state not sourced")
    except (ValueError, RuntimeError, OSError, KeyError, TypeError,
            zipfile.BadZipFile, UnicodeError, IndexError) as exc:
        errors.append(str(exc)[:180])
    result = {
        "status": "STOP_ERROR" if errors else (
            "STOP_SOURCE_BLOCKED" if blocked_seen else "STOP_REVIEW_REQUIRED"),
        "errors": errors, "source_replay_verified": not errors,
        "full_market_backtest_valid": False,
        "ordinary_historic_security_pit_verified": False,
        "adjusted_executable_pnl_valid": False,
    }
    (out / "quality_gate.json").write_bytes(canonical_json(result))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort-archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    original_zip = args.cohort_archive.read_bytes()
    if args.verify:
        gate = verify(args.out, original_zip)
        print(json.dumps(gate, sort_keys=True))
        return 2 if gate["status"] == "STOP_ERROR" else 3 if gate["status"] == "STOP_SOURCE_BLOCKED" else 0
    manifest = build_inventory(original_zip, args.out)
    print(json.dumps({"state": manifest["state"],
                      "summary": manifest["summary"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
