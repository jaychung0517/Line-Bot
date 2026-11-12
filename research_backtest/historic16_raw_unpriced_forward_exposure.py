"""Private 16-code original raw OHLCV anomaly vs frozen future valid-K exposure.

OFFLINE, NONCOMMERCIAL and RESEARCH ONLY. Exactly ONE immutable original 16-code
FinMind Free price ZIP, already archived previously. Does not fetch new prices,
recompute signal selections, drop source losers, impute OHLC, infer suspensions
or claim actual exchange sessions and price fills.

The prior original normalized series contains 26,363 *valid price bars*. The
original provider also reported 217 unpriced raw days, which are now separately
audited by two source fields:
  - 154 raw rows volume=0, money=0, and OHLC all zero;
  -  63 raw rows volume>0, money>0, but OHLC all zero.
The second category MUST NOT be interpreted as genuine executable shares or
as a provable market halt until the issuer/day is independently checked.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

PINNED_PRIVATE_SOURCE_SHA256 = (
    "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
)
STOCK_UNPRICED_ZERO = "RAW_VOLUME_ZERO_NO_OHLC_PRICE"
STOCK_UNPRICED_POSITIVE = "RAW_POSITIVE_REPORTED_VOLUME_BUT_OHLC_ALL_ZERO"
STOCK_VALID = "RAW_VOLUME_POSITIVE_AND_VALID_PRICE"
HORIZONS = (1, 3, 5, 10)
STATE = "16_HISTORIC_CODE_PRICE_UNAVAILABLE_RAW_ROWS_AND_FROZEN_EVENT_TPLUS_H_EXPOSURE"
BASELINES = {
    "original_issuer_code_episodes": 16,
    "raw_provider_stock_day_rows": 26580,
    "valid_normalized_source_price_bars": 26363,
    "unpriced_raw_rows_total": 217,
    "raw_zero_volume_no_price": 154,
    "raw_positive_volume_zero_price": 63,
    "red_2x_source_signal_dates": 2232,
}
EXPECTED_HORIZONS = {
    1: (2228, 4, 17, 10, 7),
    3: (2220, 12, 32, 25, 11),
    5: (2217, 15, 49, 39, 17),
    10: (2206, 26, 73, 57, 30),
}
STOCK_COLS = (
    "stock_id", "retrospective_exit_date", "source_rows",
    "valid_source_price_bars", "raw_zero_volume_unpriced",
    "raw_positive_volume_unpriced", "unpriced_total",
    "frozen_original_red_2x_events", "first_zero_volume_unpriced_date",
    "last_zero_volume_unpriced_date", "first_positive_volume_unpriced_date",
    "last_positive_volume_unpriced_date", "positive_volume_unpriced_has_money_rows",
    "source_normalized_matches_raw_valid_date_and_price",
    "issuer_identity_and_stock_class_PIT_verified",
)
EXPOSURE_COLS = (
    "stock_id", "horizon_subsequent_valid_stock_K",
    "original_signal_count_in_denominator", "with_complete_future_valid_K",
    "right_censored_no_Hth_future_valid_K", "signals_containing_any_unpriced_raw_row",
    "signals_containing_raw_zero_volume_unpriced",
    "signals_containing_raw_positive_volume_unpriced",
    "raw_zero_unpriced_rows_crossed_sum",
    "raw_positive_volume_unpriced_rows_crossed_sum",
    "max_unpriced_raw_rows_crossed_one_event",
    "original_TplusH_as_exchange_open_sessions_verified",
    "per_signal_actual_order_fill_verified",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canon(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def csv_bytes(fields, records) -> bytes:
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n",
                       extrasaction="raise")
    w.writeheader()
    w.writerows(records)
    return f.getvalue().encode("utf-8")


def row_class(row):
    """Only raw source semantics, never an inferred exchange trade/stop flag."""
    try:
        vol = float(row["Trading_Volume"])
        money = float(row["Trading_money"])
        oh = tuple(float(row[x]) for x in ("open", "max", "min", "close"))
    except (KeyError, ValueError, TypeError) as e:
        raise ValueError("Missing original finite source raw OHLCV fields") from e
    if (not math.isfinite(vol) or not math.isfinite(money) or
        any(not math.isfinite(x) for x in oh) or vol < 0 or money < 0):
        raise ValueError("Negative or nonfinite original source values")
    if vol == 0 and money == 0 and all(x == 0 for x in oh):
        return STOCK_UNPRICED_ZERO
    if vol > 0 and money > 0 and all(x == 0 for x in oh):
        return STOCK_UNPRICED_POSITIVE
    if (vol > 0 and all(x > 0 for x in oh)
        and oh[1] >= max(oh[0], oh[3]) and oh[2] <= min(oh[0], oh[3])
        and oh[1] >= oh[2]):
        return STOCK_VALID
    raise ValueError("Unexpected provider raw price-volume schema: STOP_REVIEW_REQUIRED")


def pinned_archive(blob):
    if sha(blob) != PINNED_PRIVATE_SOURCE_SHA256:
        raise ValueError("Original 16-code provider ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or z.testzip() is not None:
            raise ValueError("Original price ZIP CRC or duplicate name failure")
        original = {n: z.read(n) for n in names}
    if "manifest.json" not in original:
        raise ValueError("Original historic price manifest absent")
    return original


def verified_file(original, info):
    path = info["path"]
    blob = original.get(path)
    if (blob is None or sha(blob) != info["sha256"]
        or len(blob) != info["bytes"]):
        raise ValueError("Inner source SHA256 or bytes mismatch: "+path)
    return blob


def parse_stock(original, item):
    stock = item["stock_id"]
    source = json.loads(verified_file(original, item["provider_source"]))
    norm = list(csv.DictReader(io.StringIO(
        verified_file(original, item["normalized_price"]).decode("utf-8"),
        newline="")))
    if (len(source) != item["raw_rows"] or len(norm) != item["valid_bars"]):
        raise ValueError("Original per-code source row count changed")
    if not all(r.get("stock_id") == stock for r in source):
        raise ValueError("Original raw source stock ID changed")
    if not all(r.get("stock_id") == stock for r in norm):
        raise ValueError("Normalized source stock ID changed")
    source_day_index = {}
    status = []
    for i, r in enumerate(source):
        day = r["date"]
        date.fromisoformat(day)
        if day in source_day_index:
            raise ValueError("Original duplicate raw source stock/day")
        if i > 0 and source[i-1]["date"] >= day:
            raise ValueError("Original raw source is not date ordered")
        source_day_index[day] = i
        status.append(row_class(r))
    norm_index = {}
    for i, r in enumerate(norm):
        day = r["date"]
        if day in norm_index or (i > 0 and norm[i-1]["date"] >= day):
            raise ValueError("Duplicate or out-of-order normalized source")
        norm_index[day] = i
    source_valid = [r for r,s in zip(source,status) if s == STOCK_VALID]
    if [r["date"] for r in source_valid] != [r["date"] for r in norm]:
        raise ValueError("Raw valid source date coverage differs from archived normalized file")
    for raw, row in zip(source_valid, norm):
        for x, provider in (
            ("open", "open"), ("high", "max"), ("low", "min"),
            ("close", "close"), ("volume_shares", "Trading_Volume")
        ):
            if not math.isclose(float(row[x]), float(raw[provider]),
                                rel_tol=0, abs_tol=1e-7):
                raise ValueError("Raw valid OHLCV does not reproduce source normalized K: "+stock)
    if not isinstance(item["invalid_bars"],dict) or (
        len(source) - len(norm) != item["invalid_bars"].get("invalid_ohlcv", 0)
    ):
        raise ValueError("Original raw-vs-normalized invalid denominator drift")
    if item["derived_events"] is None:
        events = []
    else:
        events = list(csv.DictReader(io.StringIO(
            verified_file(original, item["derived_events"]).decode("utf-8"),
            newline="")))
    if len(events) != item["events_red_2x_after_500_bars"]:
        raise ValueError("Original source frozen red+2x count drift")
    event_days = []
    for event in events:
        day = event["date"]
        if event["stock_id"] != stock or day not in norm_index:
            raise ValueError("Original event date absent from original valid K source")
        event_days.append(day)
    if len(event_days) != len(set(event_days)):
        raise ValueError("Original repeated red+2x event source day")
    return source, status, norm, source_day_index, norm_index, event_days


def count_event_path(source_idx, norm_idx, raw_status, source, norm, t_date, h):
    if h not in HORIZONS:
        raise ValueError("Unsupported source-only valid K horizon")
    ti = norm_idx[t_date]
    if ti + h >= len(norm):
        return None
    from_i = source_idx[t_date]
    to_i = source_idx[norm[ti+h]["date"]]
    segment = raw_status[from_i + 1:to_i]
    categories = Counter(segment)
    if categories[STOCK_VALID] != h - 1:
        raise ValueError("Original source valid-K horizon changed inside raw report days")
    return {
        "zero": categories[STOCK_UNPRICED_ZERO],
        "positive": categories[STOCK_UNPRICED_POSITIVE],
        "skipped_total": categories[STOCK_UNPRICED_ZERO] + categories[STOCK_UNPRICED_POSITIVE],
    }


def compute(price_zip):
    original = pinned_archive(price_zip)
    m = json.loads(original["manifest.json"])
    quality = m["quality"]
    if (len(quality) != 16 or m["summary"]["episodes_reported"] != 16
        or m["summary"]["total_source_rows"] != BASELINES["raw_provider_stock_day_rows"]
        or m["summary"]["valid_price_bars"] != BASELINES["valid_normalized_source_price_bars"]
        or m["summary"]["red_2x_signal_days_after_500_bars"] != BASELINES["red_2x_source_signal_dates"]):
        raise ValueError("Frozen 16-code original source manifest baseline mismatch")
    codes = []
    global_counts = Counter()
    per_code = []
    forward = []
    horizon_total = {str(h):Counter() for h in HORIZONS}
    raw_amount_positive_unpriced = 0
    for item in sorted(quality, key=lambda x:x["stock_id"]):
        stock = item["stock_id"]
        if stock in codes:
            raise ValueError("One ticker reused within sample; issuer episode join missing")
        codes.append(stock)
        raw, status, norm, source_idx, norm_idx, event_days = parse_stock(original,item)
        c = Counter(status)
        global_counts.update(c)
        if c[STOCK_VALID] != len(norm):
            raise ValueError("Original source valid price bars didn't match")
        positive_invalid_dates = [r["date"] for r,s in zip(raw,status)
                                  if s == STOCK_UNPRICED_POSITIVE]
        zero_invalid_dates = [r["date"] for r,s in zip(raw,status)
                              if s == STOCK_UNPRICED_ZERO]
        positive_money_rows = sum(1 for r,s in zip(raw,status)
                                  if s == STOCK_UNPRICED_POSITIVE
                                  and float(r["Trading_money"]) > 0)
        raw_amount_positive_unpriced += positive_money_rows
        per_code.append({
            "stock_id":stock,
            "retrospective_exit_date":item["retrospective_exit_date"],
            "source_rows":len(raw),
            "valid_source_price_bars":len(norm),
            "raw_zero_volume_unpriced":c[STOCK_UNPRICED_ZERO],
            "raw_positive_volume_unpriced":c[STOCK_UNPRICED_POSITIVE],
            "unpriced_total":c[STOCK_UNPRICED_ZERO]+c[STOCK_UNPRICED_POSITIVE],
            "frozen_original_red_2x_events":len(event_days),
            "first_zero_volume_unpriced_date":zero_invalid_dates[0] if zero_invalid_dates else None,
            "last_zero_volume_unpriced_date":zero_invalid_dates[-1] if zero_invalid_dates else None,
            "first_positive_volume_unpriced_date":positive_invalid_dates[0] if positive_invalid_dates else None,
            "last_positive_volume_unpriced_date":positive_invalid_dates[-1] if positive_invalid_dates else None,
            "positive_volume_unpriced_has_money_rows":positive_money_rows,
            "source_normalized_matches_raw_valid_date_and_price":True,
            "issuer_identity_and_stock_class_PIT_verified":False,
        })
        for h in HORIZONS:
            counts = Counter()
            counts["signal_denominator"] = len(event_days)
            for day in event_days:
                leg = count_event_path(source_idx,norm_idx,status,raw,norm,day,h)
                if leg is None:
                    counts["censored"]+=1
                    continue
                counts["complete"]+=1
                counts["raw_zero_crossed"]+=leg["zero"]
                counts["raw_positive_crossed"]+=leg["positive"]
                counts["max_ignored"] = max(counts["max_ignored"], leg["skipped_total"])
                if leg["skipped_total"]>0:counts["signals_any"]+=1
                if leg["zero"]>0:counts["signals_zero"]+=1
                if leg["positive"]>0:counts["signals_positive"]+=1
            if counts["signal_denominator"] != counts["complete"]+counts["censored"]:
                raise ValueError("Original source event denominator not preserved")
            global_row = horizon_total[str(h)]
            for key,val in counts.items():
                if key!="max_ignored":global_row[key]+=val
                else:global_row[key]=max(global_row[key],val)
            forward.append({
                "stock_id":stock,"horizon_subsequent_valid_stock_K":h,
                "original_signal_count_in_denominator":counts["signal_denominator"],
                "with_complete_future_valid_K":counts["complete"],
                "right_censored_no_Hth_future_valid_K":counts["censored"],
                "signals_containing_any_unpriced_raw_row":counts["signals_any"],
                "signals_containing_raw_zero_volume_unpriced":counts["signals_zero"],
                "signals_containing_raw_positive_volume_unpriced":counts["signals_positive"],
                "raw_zero_unpriced_rows_crossed_sum":counts["raw_zero_crossed"],
                "raw_positive_volume_unpriced_rows_crossed_sum":counts["raw_positive_crossed"],
                "max_unpriced_raw_rows_crossed_one_event":counts["max_ignored"],
                "original_TplusH_as_exchange_open_sessions_verified":False,
                "per_signal_actual_order_fill_verified":False,
            })
    if len(codes)!=16:
        raise ValueError("Wrong frozen issuer episode code count")
    counters = {
        "original_issuer_code_episodes":len(codes),
        "raw_provider_stock_day_rows":sum(x["source_rows"] for x in per_code),
        "valid_normalized_source_price_bars":global_counts[STOCK_VALID],
        "unpriced_raw_rows_total":(global_counts[STOCK_UNPRICED_ZERO]+
                                   global_counts[STOCK_UNPRICED_POSITIVE]),
        "raw_zero_volume_no_price":global_counts[STOCK_UNPRICED_ZERO],
        "raw_positive_volume_zero_price":global_counts[STOCK_UNPRICED_POSITIVE],
        "red_2x_source_signal_dates":sum(x["frozen_original_red_2x_events"] for x in per_code),
    }
    if counters != BASELINES or raw_amount_positive_unpriced != 63:
        raise ValueError("Frozen original raw source distribution/exact 63 positive vol-money unpriced drift")
    agg={}
    for h in HORIZONS:
        c=horizon_total[str(h)]
        entry={
            "original_signal_denominator":c["signal_denominator"],
            "complete_future_valid_stock_K":c["complete"],
            "right_censored":c["censored"],
            "signal_paths_with_any_unpriced_raw_record":c["signals_any"],
            "signal_paths_with_zero_volume_unpriced_raw_record":c["signals_zero"],
            "signal_paths_with_positive_volume_unpriced_raw_record":c["signals_positive"],
            "raw_zero_volume_unpriced_rows_crossed_sum":c["raw_zero_crossed"],
            "raw_positive_volume_unpriced_rows_crossed_sum":c["raw_positive_crossed"],
            "max_unpriced_raw_rows_crossed_any_signal":c["max_ignored"],
        }
        assert entry["original_signal_denominator"]==2232
        check=EXPECTED_HORIZONS[h]
        if (entry["complete_future_valid_stock_K"],
            entry["right_censored"],
            entry["signal_paths_with_any_unpriced_raw_record"],
            entry["signal_paths_with_zero_volume_unpriced_raw_record"],
            entry["signal_paths_with_positive_volume_unpriced_raw_record"]) != check:
            raise ValueError("Original source event exposure baseline mismatch T+"+str(h))
        agg[f"tplus{h}_VALID_K_NOT_MARKET_SESSIONS"]=entry
    first5 = [r for r in forward if r["stock_id"]=="8053"
              and r["horizon_subsequent_valid_stock_K"]==5][0]
    if first5["signals_containing_any_unpriced_raw_row"]!=41:
        raise ValueError("Original 8053 T+5 future path QA gate drifted")
    cfile=csv_bytes(STOCK_COLS,per_code)
    hfile=csv_bytes(EXPOSURE_COLS,forward)
    manifest={
        "schema_version":1,"state":STATE,
        "original_source_archive_zip_sha256":PINNED_PRIVATE_SOURCE_SHA256,
        "source_private_finmind_free_NONCOMMERCIAL":True,
        "no_new_source_market_data_requests":True,
        "raw_source_original_shas_all_16_verified":True,
        "raw_and_normalized_original_ohlcv_exactly_reconciled":True,
        "source_frozen_volume_signal_file_sha256_all_verified":True,
        "per_code_rows":len(per_code),"source_event_forward_code_horizon_rows":len(forward),
        "source_denominators":counters,
        "total_positive_volume_zero_ohlc_source_rows_with_positive_reported_money":
            raw_amount_positive_unpriced,
        "source_unpriced_rows_are_not_proven_official_no_trade_or_halt":True,
        "source_volume_positive_with_zero_OHLC_IS_NOT_VERIFIED_EXECUTABLE":True,
        "first_6149_2008_JunJul_zero_quote_case_independently_official_spot_checked":True,
        "8053_source_Tplus5_event_paths_crossing_unpriced_rows":
            first5["signals_containing_any_unpriced_raw_row"],
        "global_event_forward_horizons":agg,
        "future_unpriced_rows_are_EXPOST_quality_not_Tclose_features":True,
        "H_valid_stock_K_is_not_verified_H_exchange_sessions":True,
        "original_issuer_security_class_PIT_verified":False,
        "all_2006_2025_ordinary_stock_member_day_universe_verified":False,
        "official_daily_status_of_8705_8053_5505_verified":False,
        "all_historical_corporate_actions_and_cashflows_verified":False,
        "realizable_Tplus1_open_order_fills_fees_and_taxes_verified":False,
        "full_market_aftercost_out_of_sample_profitability_proven":False,
        "by_stock_csv_sha256":sha(cfile),
        "by_stock_csv_bytes":len(cfile),
        "frozen_event_forward_csv_sha256":sha(hfile),
        "frozen_event_forward_csv_bytes":len(hfile),
    }
    return {
        "per_code_original_unpriced_source_quality.csv":cfile,
        "per_code_frozen_signal_forward_unpriced_exposure.csv":hfile,
        "manifest.json":canon(manifest),
        "quality_gate.json":canon({
            "status":"STOP_REVIEW_REQUIRED","errors":[],
            "all_16_original_raw_and_valid_K_correctly_replayed":True,
            "no_original_red_2x_events_or_matched_controls_changed":True,
            "do_not_impute_zero_OHLC_or_call_it_a_trade":True,
            "not_full_PIT_universe_or_executable_adjusted_market_PnL":True,
        }),
    }


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original-16-price-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    files=compute(a.original_16_price_zip.read_bytes())
    if a.verify:
        for name, content in files.items():
            target=a.out/name
            if target.is_symlink() or not target.is_file() or target.read_bytes()!=content:
                raise ValueError("Independent source-only exact byte reprocessing mismatched: "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,content in files.items():
            (a.out/name).write_bytes(content)
    m=json.loads(files["manifest.json"])
    print(json.dumps({
        "source_rows":m["source_denominators"]["raw_provider_stock_day_rows"],
        "valid_stock_K":m["source_denominators"]["valid_normalized_source_price_bars"],
        "unpriced_raw_zero_volume":m["source_denominators"]["raw_zero_volume_no_price"],
        "unpriced_raw_positive_reported_volume":m["source_denominators"]["raw_positive_volume_zero_price"],
        "original_source_events":m["source_denominators"]["red_2x_source_signal_dates"],
        "tplus5":m["global_event_forward_horizons"]["tplus5_VALID_K_NOT_MARKET_SESSIONS"],
        "tplus10":m["global_event_forward_horizons"]["tplus10_VALID_K_NOT_MARKET_SESSIONS"],
        "quality_gate":"STOP_REVIEW_REQUIRED",
        "verify_exact_bytes":a.verify,
    },sort_keys=True,ensure_ascii=False))


if __name__=="__main__":
    main()
