"""FinMind Free source-only, one-hour-rate-budget, resumable TWSE+TPEx candidate acquisition.

No signals, returns, net R, brokerage or production changes. Source candidates
are retrospective code leads, NOT an issuer-day PIT ordinary-share denominator.
Only a private GitHub artifact/owner-private Drive may hold original responses.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from research_backtest import p0_year1_finmind_candidate_ledger as universe

SCHEMA = "P0_FINMIND_FREE_YEAR1_FULL_MARKET_CANDIDATES_BATCH_STATE_V1"
API = "https://api.finmindtrade.com/api/v4/data"
START = "2023-01-01"
YEAR1_START = "2025-11-13"
END = "2026-11-13"
MAX_AUTH_REQUESTS_PER_ROLLING_HOUR = 570
# The older-history workflow alone injects a live shared-token quota reader.
# Other (original) collectors keep unchanged behavior and no new API calls.
HISTORIC_QUOTA_RECHECK_EVERY = 20
HISTORIC_SHARED_TOKEN_RESERVED_CALLS = 100
MAX_ANON_REQUESTS_PER_ROLLING_HOUR = 260
MAX_SINGLE_BODY_BYTES = 5_000_000
SOURCE_FIELDS = frozenset(("date","stock_id","open","max","min","close",
                           "Trading_Volume","Trading_money"))
CODE = re.compile(r"^[0-9]{4}$")


class QuotaStop(Exception):
    """No request retry: next scheduled run resumes from frozen state."""


class ProviderStop(Exception):
    """Unavailable provider or transport; never pretend omitted codes were fetched."""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True,
                       separators=(",",":"), allow_nan=False) + "\n").encode("utf-8")


def candidate_ids(info_records: list[dict], exit_records: list[dict]) -> list[str]:
    codes = {str(row.get("stock_id","")) for row in info_records
             if row.get("type") in ("twse","tpex")
             and CODE.fullmatch(str(row.get("stock_id","")))}
    codes |= {str(row.get("stock_id","")) for row in exit_records
              if CODE.fullmatch(str(row.get("stock_id","")))}
    return sorted(codes)


def seeds(info_zip: Path, other_zip: Path) -> tuple[list[str],dict]:
    info, info_sha = universe.read_source(
        info_zip, universe.SOURCE_ZIPS["info"], "TaiwanStockInfo")
    exits, exit_sha = universe.read_source(
        other_zip, universe.SOURCE_ZIPS["other"], "TaiwanStockDelisting")
    ids = candidate_ids(info, exits)
    if not ids or len(ids) > 10000:
        raise ValueError("Invalid source-derived candidate roster")
    return ids, {
        "info_original_zip_sha256": universe.SOURCE_ZIPS["info"],
        "delist_original_zip_sha256": universe.SOURCE_ZIPS["other"],
        "info_original_response_sha256": info_sha,
        "delist_original_response_sha256": exit_sha,
        "info_source_rows": len(info),
        "exit_source_rows": len(exits),
        "ordinary_share_historic_membership_verified": False,
        "candidate_not_historical_issuer_denominator": True,
    }


def new_state(codes: list[str], provenance: dict) -> dict:
    return {
        "schema": SCHEMA,
        "provider": "FinMind Free noncommercial, private research; source attribution required",
        "requested_start": START,
        "requested_end": END,
        "research_year1_start": YEAR1_START,
        "candidate_code_list_sha256": sha(canonical({"codes":codes})),
        "codes": codes,
        "source_provenance": provenance,
        "completed": {},
        "recent_request_epoch_seconds": [],
        "runs": [],
        "full_historical_ordinary_issuer_day_coverage": False,
        "full_company_actions_verified": False,
        "full_500_bar_warmup_verified": False,
        "first_formal_all_market_backtest_enabled": False,
        "quality_gate": "STOP_REVIEW_REQUIRED",
    }


def restore_state(zippath: Path, codes: list[str], provenance: dict) -> dict:
    with zipfile.ZipFile(zippath) as z:
        if z.testzip() is not None:
            raise ValueError("Prior state ZIP CRC failed")
        names = z.namelist()
        if names != ["state.json"]:
            raise ValueError("Prior state ZIP has unexpected members")
        state = json.loads(z.read("state.json"))
    if (state.get("schema") != SCHEMA or state.get("codes") != codes
            or state.get("source_provenance") != provenance
            or state.get("candidate_code_list_sha256") !=
                sha(canonical({"codes":codes}))
            or state.get("quality_gate") != "STOP_REVIEW_REQUIRED"
            or state.get("first_formal_all_market_backtest_enabled") is not False
            or not isinstance(state.get("completed"),dict)
            or not isinstance(state.get("recent_request_epoch_seconds"),list)):
        raise ValueError("Prior state/source provenance changed; stop, do not restart")
    if any(c not in codes or not CODE.fullmatch(c)
           for c in state["completed"]):
        raise ValueError("Unknown completed code in checkpoint")
    for value in state["completed"].values():
        if (value.get("state") not in ("ORIGINAL_SOURCE_REPLAYED","SOURCE_REVIEW_REQUIRED")
                or not re.fullmatch("[a-f0-9]{64}",str(value.get("raw_response_sha256","")))
                or not value.get("archive_run_id")):
            raise ValueError("Invalid prior source record in checkpoint")
    return state


def parse_numeric(value, *, integer=False) -> Decimal:
    try:
        n = Decimal(str(value).replace(",",""))
    except (InvalidOperation,ValueError,TypeError) as exc:
        raise ValueError("Non-numeric source quote") from exc
    if not n.is_finite() or n < 0 or (integer and n != n.to_integral_value()):
        raise ValueError("Negative/nonfinite or fractional source volume")
    return n


def inspect(code: str, raw: bytes) -> dict:
    if not raw or len(raw) > MAX_SINGLE_BODY_BYTES:
        raise ValueError("Empty/oversized source")
    try:
        envelope = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError,json.JSONDecodeError) as exc:
        raise ValueError("Malformed source JSON") from exc
    if not isinstance(envelope,dict):
        raise ValueError("Malformed source envelope")
    status = str(envelope.get("status"))
    if status in ("402","429"):
        raise QuotaStop("Provider account rate-limit/plan threshold; wait")
    if status != "200" or not isinstance(envelope.get("data"),list):
        raise ProviderStop("Provider did not return a valid Free price source")
    rows = envelope["data"]
    if len(rows) > 1600:
        raise ValueError("Provider unexpectedly returned too many single-code years")
    days=set()
    valid=invalid=year_valid=warmup_valid=0
    invalid_examples=[]
    for row in rows:
        if not isinstance(row,dict) or not SOURCE_FIELDS.issubset(row):
            raise ValueError("Required per-code OHLCV schema missing")
        if str(row["stock_id"]) != code:
            raise ValueError("Wrong stock ID in source response")
        day=dt.date.fromisoformat(str(row["date"])).isoformat()
        if day < START or day > END or day in days:
            raise ValueError("Out-of-range or duplicate source date")
        days.add(day)
        o,h,l,c=(parse_numeric(row[k]) for k in ("open","max","min","close"))
        volume=parse_numeric(row["Trading_Volume"],integer=True)
        money=parse_numeric(row["Trading_money"])
        if min(o,h,l,c,volume,money) <= 0 or h < max(o,l,c) or l > min(o,h,c):
            invalid+=1
            if len(invalid_examples)<5:
                invalid_examples.append({"date":day,"reason":"ZERO_OR_INCONSISTENT_SOURCE_OHLCV"})
        else:
            valid+=1
            if YEAR1_START <= day <= END:
                year_valid+=1
            if START <= day < YEAR1_START:
                warmup_valid+=1
    return {
        "source_rows": len(rows),
        "source_distinct_days": len(days),
        "first_observed_date": min(days) if days else None,
        "last_observed_date": max(days) if days else None,
        "priced_valid_source_bars": valid,
        "unpriced_or_inconsistent_bars": invalid,
        "year1_valid_source_bars": year_valid,
        "pre_event_window_valid_source_bars": warmup_valid,
        "has_at_least_500_prior_aggregate_bars": warmup_valid >= 500,
        "invalid_examples": invalid_examples,
        "empty_is_unknown_not_delisted_or_halted": len(rows) == 0,
        "historic_ordinary_PIT_classification_verified": False,
        "corporate_action_economic_entitlements_verified": False,
    }


def make_url(code: str) -> str:
    if not CODE.fullmatch(code):
        raise ValueError("Unapproved stock code")
    return API + "?" + urllib.parse.urlencode({
        "dataset":"TaiwanStockPrice","data_id":code,
        "start_date":START,"end_date":END})


def get_source(code: str, token: str, opener=urllib.request.urlopen) -> bytes:
    uri=make_url(code)
    headers={"Accept":"application/json",
             "User-Agent":"TWVolumeP0PrivateFreeMarketSourceCollector/1.0"}
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(uri,headers=headers)
    try:
        with opener(req,timeout=25) as response:
            if hasattr(response,"geturl") and response.geturl()!=uri:
                raise ProviderStop("Provider redirected")
            b=response.read(MAX_SINGLE_BODY_BYTES+1)
    except urllib.error.HTTPError as exc:
        if exc.code in (402,429):
            raise QuotaStop("Provider HTTP rate limit; wait") from exc
        raise ProviderStop("Provider HTTP "+str(exc.code)) from exc
    except (urllib.error.URLError,TimeoutError,ConnectionError) as exc:
        raise ProviderStop("Provider connectivity failed") from exc
    if not b or len(b)>MAX_SINGLE_BODY_BYTES:
        raise ProviderStop("Provider body too large or missing")
    return b


def write_state(state: dict, folder:Path) -> None:
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"state.json").write_bytes(canonical(state))


def save_csv(state:dict, folder:Path) -> None:
    with (folder/"download_coverage.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f)
        w.writerow(("source_stock_code","source_state","source_rows",
                    "year1_valid_bars","warmup_valid_bars","source_sha256",
                    "original_archive_run_id","ordinary_share_PIT_verified"))
        for code in state["codes"]:
            r=state["completed"].get(code,{})
            q=r.get("source_observed",{})
            w.writerow((code,r.get("state","PENDING"),q.get("source_rows",""),
                        q.get("year1_valid_source_bars",""),
                        q.get("pre_event_window_valid_source_bars",""),
                        r.get("raw_response_sha256",""),
                        r.get("archive_run_id",""),"false"))


def collect(info_zip:Path, other_zip:Path, prior_state_zip:Path|None,
            output:Path, run_id:str, token:str, max_calls:int|None=None,
            downloader=get_source, sleeper=time.sleep, clock=time.time,
            quota_reader=None, quota_recheck_every:int=HISTORIC_QUOTA_RECHECK_EVERY,
            quota_reserve:int=HISTORIC_SHARED_TOKEN_RESERVED_CALLS) -> dict:
    if output.exists():
        raise FileExistsError("Refuse to overwrite a prior raw source batch")
    if type(quota_recheck_every) is not int or not 1 <= quota_recheck_every <= 50:
        raise ValueError("Invalid historic shared-token quota recheck size")
    if type(quota_reserve) is not int or not 50 <= quota_reserve <= 200:
        raise ValueError("Historic shared-token quota must preserve safety reserve")
    codes,provenance=seeds(info_zip,other_zip)
    state=(restore_state(prior_state_zip,codes,provenance)
           if prior_state_zip else new_state(codes,provenance))
    if not re.fullmatch(r"[0-9]{7,20}",run_id):
        raise ValueError("Run ID must be numeric GitHub run ID")
    cap=MAX_AUTH_REQUESTS_PER_ROLLING_HOUR if token else MAX_ANON_REQUESTS_PER_ROLLING_HOUR
    if max_calls is not None:
        if max_calls<0 or max_calls>cap:
            raise ValueError("Exceeded configured hour request ceiling")
        cap=min(cap,max_calls)
    (output/"batch"/"raw").mkdir(parents=True,exist_ok=False)
    (output/"state").mkdir(parents=True)
    (output/"qa").mkdir(parents=True)
    attempts=0
    quota_checks=0
    admitted=0
    price_rows=0
    stop_reason="BATCH_BUDGET_REACHED"
    latest_request_at=None
    for code in codes:
        if code in state["completed"]:
            continue
        if attempts>=cap:
            break
        now=float(clock())
        recent=[t for t in state["recent_request_epoch_seconds"]
                if 0<=now-float(t)<3600]
        state["recent_request_epoch_seconds"]=recent
        if len(recent)>=cap:
            stop_reason="ROLLING_3600_SECOND_BUDGET_REACHED"
            break
        # This optional history-only guard checks the ACCOUNT-WIDE count,
        # not merely our own previous-request timestamps. Fail closed on
        # broken quota API; never silently fall back to 600 anonymous GETs.
        if quota_reader is not None and attempts % quota_recheck_every == 0:
            try:
                usage=quota_reader(token)
                quota_checks+=1
                used,limit=usage["user_count"],usage["api_request_limit"]
                next_block=min(quota_recheck_every,cap-attempts)
                if (type(used) is not int or type(limit) is not int or
                        not 0 <= used <= limit or not 300 <= limit <= 20000 or
                        used+next_block > min(600,limit)-quota_reserve):
                    stop_reason="SHARED_FINMIND_TOKEN_QUOTA_RESERVED_STOP"
                    break
            except (RuntimeError,ValueError,KeyError,TypeError,OverflowError,OSError):
                stop_reason="SHARED_FINMIND_TOKEN_QUOTA_CHECK_FAILED_STOP"
                break
        if latest_request_at is not None:
            gap=now-latest_request_at
            if gap<1.1:
                sleeper(1.1-gap)
        now=float(clock())
        state["recent_request_epoch_seconds"].append(now)
        latest_request_at=now
        attempts+=1
        try:
            raw=downloader(code,token)
            observed=inspect(code,raw)
        except QuotaStop:
            stop_reason="PROVIDER_QUOTA_402_OR_429_STOP"
            break
        except ProviderStop:
            stop_reason="PROVIDER_UNAVAILABLE_STOP_NO_INFERRED_ZERO_BARS"
            break
        except (ValueError,TypeError,KeyError,OverflowError):
            stop_reason="SOURCE_SCHEMA_OR_INTEGRITY_EXCEPTION_REQUIRES_REVIEW"
            break
        file=output/"batch"/"raw"/f"{code}.json"
        file.write_bytes(raw)
        source_record={
            "state":"ORIGINAL_SOURCE_REPLAYED" if observed["source_rows"] and observed["priced_valid_source_bars"] else "SOURCE_REVIEW_REQUIRED",
            "raw_response_sha256":sha(raw),
            "raw_response_bytes":len(raw),
            "archive_run_id":run_id,
            "source_observed":observed,
        }
        state["completed"][code]=source_record
        admitted+=1
        price_rows+=observed["source_rows"]
        if admitted%25==0:
            write_state(state,output/"state")
    if len(state["completed"])==len(codes):
        stop_reason="ALL_SOURCE_CANDIDATE_REQUESTS_FINISHED"
    batch=[]
    for path in sorted((output/"batch"/"raw").glob("*.json")):
        code=path.stem
        rec=state["completed"][code]
        blob=path.read_bytes()
        if len(blob)!=rec["raw_response_bytes"] or sha(blob)!=rec["raw_response_sha256"]:
            raise ValueError("Local source original SHA256 replay failed")
        if inspect(code,blob)!=rec["source_observed"]:
            raise ValueError("Local source rows changed after acquisition")
        batch.append({"code":code, "raw_response_sha256":rec["raw_response_sha256"],
                      "source_rows":rec["source_observed"]["source_rows"],
                      "year1_valid_source_bars":rec["source_observed"]["year1_valid_source_bars"]})
    now=float(clock())
    state["recent_request_epoch_seconds"]=[
        float(t) for t in state["recent_request_epoch_seconds"]
        if 0<=now-float(t)<3600]
    summary={
        "schema": SCHEMA, "run_id":run_id,"start_date": START,"end_date": END,
        "authenticated_token_present":bool(token),
        "budget_per_rolling_3600_sec":cap,
        "shared_token_quota_checks":quota_checks,
        "shared_token_reserve_calls":quota_reserve if quota_reader is not None else None,
        "actual_request_attempts_this_run":attempts,
        "new_stock_source_files_sha_replayed":len(batch),
        "new_stock_original_price_rows":price_rows,
        "cumulative_stock_codes_with_source_response":len(state["completed"]),
        "total_source_candidate_codes":len(codes),
        "pending_codes":len(codes)-len(state["completed"]),
        "download_complete_for_candidates":len(state["completed"])==len(codes),
        "provider_stop_reason":stop_reason,
        "historical_ordinary_issuer_day_complete":False,
        "quality_gate":"STOP_REVIEW_REQUIRED",
    }
    state["runs"].append(summary)
    state["runs"]=state["runs"][-20:]
    write_state(state,output/"state")
    save_csv(state,output/"qa")
    (output/"batch"/"batch_manifest.json").write_bytes(canonical({
        "schema":SCHEMA,"run_id":run_id,"observed":batch,
        "license":"FinMind Free private noncommercial research; not redistributable",
        "provenance_source_zip_sha":provenance,"quality_gate":"STOP_REVIEW_REQUIRED",
    }))
    (output/"qa"/"quality_gate.json").write_bytes(canonical(summary))
    return summary


def verify_batch(path:Path) -> dict:
    raw_manifest=json.loads((path/"batch_manifest.json").read_bytes())
    if raw_manifest.get("schema")!=SCHEMA or raw_manifest.get("quality_gate")!="STOP_REVIEW_REQUIRED":
        raise ValueError("Tampered batch manifest")
    n=0
    rows=0
    for r in raw_manifest["observed"]:
        code=r["code"]
        if not CODE.fullmatch(code):
            raise ValueError("Invalid batch code")
        p=path/"raw"/(code+".json")
        if p.is_symlink():
            raise ValueError("Symlink original raw not allowed")
        b=p.read_bytes()
        if sha(b)!=r["raw_response_sha256"]:
            raise ValueError("Tampered batch source original")
        s=inspect(code,b)
        if s["source_rows"]!=r["source_rows"] or s["year1_valid_source_bars"]!=r["year1_valid_source_bars"]:
            raise ValueError("Derived response data changed")
        rows+=s["source_rows"]
        n+=1
    if len(list((path/"raw").glob("*.json")))!=n:
        raise ValueError("Unmanifested raw source in batch")
    return {"verified_new_codes":n,"verified_raw_source_price_rows":rows,
            "status":"STOP_REVIEW_REQUIRED"}


def verify_checkpoint(path:Path) -> dict:
    s=json.loads((path/"state.json").read_bytes())
    if (s.get("schema")!=SCHEMA or s.get("quality_gate")!="STOP_REVIEW_REQUIRED"
            or s.get("first_formal_all_market_backtest_enabled") is not False
            or s.get("candidate_code_list_sha256")!=sha(canonical({"codes":s.get("codes")}))):
        raise ValueError("Corrupt/incompatible download checkpoint")
    if not isinstance(s.get("completed"),dict) or len(s["completed"])>len(s["codes"]):
        raise ValueError("Completed source ledger corrupt")
    return {"candidate_codes":len(s["codes"]),"completed_source_responses":len(s["completed"]),
            "pending_source_responses":len(s["codes"])-len(s["completed"]),
            "full_year_formal_backtest":False,"gate":"STOP_REVIEW_REQUIRED"}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--info-zip",type=Path)
    parser.add_argument("--other-zip",type=Path)
    parser.add_argument("--previous-state-zip",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--verify-batch",type=Path)
    parser.add_argument("--verify-state",type=Path)
    parser.add_argument("--max-calls",type=int)
    args=parser.parse_args()
    if args.verify_batch or args.verify_state:
        if args.verify_batch:
            print(json.dumps(verify_batch(args.verify_batch),sort_keys=True))
        if args.verify_state:
            print(json.dumps(verify_checkpoint(args.verify_state),sort_keys=True))
        return
    if not (args.info_zip and args.other_zip and args.out and args.run_id):
        parser.error("Collection requires source ZIPs, out and run-id")
    token=os.getenv("FINMIND_API_TOKEN","").strip()
    result=collect(args.info_zip,args.other_zip,args.previous_state_zip,args.out,
                   args.run_id,token,max_calls=args.max_calls)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
