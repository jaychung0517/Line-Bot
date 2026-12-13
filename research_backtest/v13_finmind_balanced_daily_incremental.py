"""Owner-private, budget-shared TWSE+TPEx daily source and TAIEX PRICE sync.

Only collects post-2026-11-13 daily source originals, never recreates the
previous full historic archives. One job serializes both datasets; token-wide
FinMind Free hourly usage is checked throughout. All originals are private.
No E0-E4 trading, returns, official PIT or TWSE history certification here.
"""
from __future__ import annotations
import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time as _time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as spotbase

SCHEMA = "V13_FINMIND_FREE_BALANCED_POST_20261113_DAILY_V1"
BASELINE_END = "2026-11-13"
MAX_SOURCE_GETS = 550
RESERVE_REQUESTS = 50
METER_EVERY = 20
MAX_RAW_BYTES = 3_000_000
SOURCE_PACE_SECONDS = 1.0
ENDPOINT = "https://api.finmindtrade.com/api/v4/data"
STOCK_SOURCE = "TaiwanStockPrice"
SPOT_SOURCE = "TaiwanVariousIndicators5Seconds"
STOCK_ID = re.compile(r"^[0-9]{4}$")
SHA = re.compile(r"^[a-f0-9]{64}$")
UNPRICED_STOCK_REPLY = "SOURCE_UNPRICED_ACTIVITY_REQUIRES_PIT_REVIEW"
ZERO_ACTIVITY_STOCK_REPLY = "SOURCE_ZERO_ACTIVITY_NOT_PROOF_OF_DELIST_OR_HALT"


def canon(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def digest(x): return hashlib.sha256(x).hexdigest()


def zip_state(path:Path):
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None or z.namelist()!=["state.json"]:
            raise ValueError("Untrusted previous checkpoint zip")
        return json.loads(z.read("state.json"))


def verify_baselines(stock_path: Path, spot_path: Path):
    st, ix = zip_state(stock_path), zip_state(spot_path)
    if (st.get("schema")!="P0_FINMIND_FREE_YEAR1_FULL_MARKET_CANDIDATES_BATCH_STATE_V1" or
            st.get("requested_end")!=BASELINE_END or
            st.get("codes")!=sorted(set(st.get("codes",[]))) or
            len(st.get("codes",[]))<1900 or len(st.get("completed",{}))!=len(st["codes"]) or
            not all(STOCK_ID.fullmatch(x) for x in st["codes"])):
        raise ValueError("Stock historical code roster/source completion is not proven")
    if (ix.get("schema")!=spotbase.SCHEMA or
            ix.get("end")!=BASELINE_END or ix.get("calendar_date_count")!=1262 or
            not ix.get("pilot_verified") or len(ix.get("completed",{}))!=1262 or
            ix.get("review_required")):
        raise ValueError("Historic TAIEX price day checkpoint not proven")
    if set(ix["completed"]) and max(ix["completed"]) != BASELINE_END:
        raise ValueError("Historic TAIEX must terminate on shared stock end date")
    return {
        "schema":SCHEMA,
        "baseline_end":BASELINE_END,
        "codes":st["codes"],
        "base_stock_roster_sha256":digest(canon(st["codes"])),
        "base_index_state_sha256":digest(canon(ix)),
        "spot":{}, "index_pending":{}, "stock_days":{},
        "batch_history":[], "official_spot_all_days_accepted":False,
        "historic_issuer_day_pit_accepted":False,
    }


def load_state(prior:Path|None, stock_base:Path|None, spot_base:Path|None):
    if prior:
        state=zip_state(prior)
        if (state.get("schema")!=SCHEMA or state.get("baseline_end")!=BASELINE_END or
                not isinstance(state.get("spot"),dict) or
                not isinstance(state.get("stock_days"),dict) or
                not isinstance(state.get("index_pending"),dict) or
                not isinstance(state.get("codes"),list) or
                len(state["codes"])<1900 or
                state["codes"]!=sorted(set(state["codes"])) or
                not all(STOCK_ID.fullmatch(x) for x in state["codes"]) or
                state.get("official_spot_all_days_accepted") is not False):
            raise ValueError("Wrong daily incremental checkpoint source namespace")
        return state
    if not stock_base or not spot_base:
        raise ValueError("First daily run requires both private historic sources")
    return verify_baselines(stock_base,spot_base)


def latest_eligible(now:datetime)->date:
    if now.tzinfo is None: raise ValueError("Need offset-aware UTC time")
    local=(now.astimezone(timezone.utc)+timedelta(hours=8))
    day=local.date()
    if local.time()<time(17,30): day-=timedelta(days=1)
    return day


def weekdays_after(last:str,target:date):
    d=date.fromisoformat(last)+timedelta(days=1)
    out=[]
    while d<=target:
        if d.weekday()<5:out.append(d.isoformat())
        d+=timedelta(days=1)
    return out


def stock_parse(raw:bytes,code:str,day:str):
    if len(raw)>MAX_RAW_BYTES or not raw or raw[:1]==b"<":
        raise ValueError("Oversized or nonJSON stock provider body")
    j=json.loads(raw)
    if j.get("status")!=200 or not isinstance(j.get("data"),list):
        raise RuntimeError("Provider status/permissions unexpectedly changed")
    rows=j["data"]
    if len(rows)>1: raise ValueError("Single stock/day expected <=1 daily bar")
    if not rows:
        return {"raw_sha256":digest(raw),"rows":0,"status":"SOURCE_EMPTY_NOT_PROOF_OF_DELIST_OR_HALT"}
    x=rows[0]
    keys=("date","stock_id","open","max","min","close","Trading_Volume","Trading_money")
    if not isinstance(x,dict) or not all(k in x for k in keys) or x["date"]!=day or str(x["stock_id"])!=code:
        raise ValueError("Stock source code/date/OHLCV fields not matching")
    nums=[float(str(x[k]).replace(",","")) for k in keys[2:]]
    o,h,l,c,v,m=nums
    import math
    if not all(math.isfinite(n) for n in nums):
        raise ValueError("Non-finite stock source OHLCV")
    if o == h == l == c == 0 and v > 0 and m > 0:
        return {"raw_sha256": digest(raw), "rows": 1, "status": UNPRICED_STOCK_REPLY}
    if o == h == l == c == v == m == 0 and float(x.get("Trading_turnover", -1)) == 0:
        return {"raw_sha256": digest(raw), "rows": 1, "status": ZERO_ACTIVITY_STOCK_REPLY}
    if min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,c) or v<0 or m<0:
        raise ValueError("Invalid stock source OHLCV")
    return {"raw_sha256":digest(raw),"rows":1,"status":"OHLCV_SOURCE_CANDIDATE_NOT_PIT_VERIFIED"}


def prior_stock_reviews(state):
    for day, day_state in state["stock_days"].items():
        for code, info in day_state.get("review", {}).items():
            run_id = info.get("archive_run_id", "")
            if (date.fromisoformat(day).isoformat() != day or not STOCK_ID.fullmatch(code)
                    or not re.fullmatch(r"[0-9]+", run_id)
                    or not SHA.fullmatch(info.get("raw_sha256", ""))):
                raise ValueError("Invalid previous stock review provenance")
            yield day, code, info


def reconcile_unpriced_stock_replies(state, originals_dir):
    for day, code, info in list(prior_stock_reviews(state)):
        if originals_dir is None:
            raise ValueError("Unresolved prior stock source review; original archive required")
        run_id = info["archive_run_id"]
        with zipfile.ZipFile(originals_dir / f"{run_id}.zip") as archive:
            member = archive.getinfo(f"raw/stock/{day}/{code}.json")
            if member.file_size > MAX_RAW_BYTES:
                raise ValueError("Oversized previous reviewed stock reply")
            raw = archive.read(member)
        if digest(raw) != info["raw_sha256"]:
            raise ValueError("Previous reviewed stock reply SHA mismatch")
        reply = stock_parse(raw, code, day)
        if reply["status"] not in (UNPRICED_STOCK_REPLY, ZERO_ACTIVITY_STOCK_REPLY):
            raise ValueError("Unresolved prior stock source review; no silent skip")
        day_state = state["stock_days"][day]
        day_state["completed"][code] = {**reply, "archive_run_id": run_id}
        del day_state["review"][code]


def url(dataset:str,day:str,code:str|None=None):
    p={"dataset":dataset,"start_date":day}
    if code:
        if not STOCK_ID.fullmatch(code):raise ValueError("Invalid stock ID")
        p.update(data_id=code,end_date=day)
    return ENDPOINT+"?"+urllib.parse.urlencode(p)


def http_get(dataset:str,day:str,code:str|None,token:str):
    request=urllib.request.Request(url(dataset,day,code),headers={
        "Authorization":"Bearer "+token,"Accept":"application/json",
        "User-Agent":"PrivateV13-BalancedIncremental/1.0"})
    try:
        with urllib.request.urlopen(request,timeout=40) as rsp:
            if rsp.status!=200:raise RuntimeError("Non-200 provider response")
            raw=rsp.read(MAX_RAW_BYTES+1)
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,OSError) as e:
        raise RuntimeError("Source HTTP/transport failed; stop batch") from e
    if not raw or len(raw)>MAX_RAW_BYTES:raise RuntimeError("Source missing/oversize; stop")
    return raw


def validate_complete_spot(raw:bytes,day:str):
    row=spotbase.parse_day(raw,day)
    if (row["row_count"]!=3241 or
            row["first_observed_timestamp"]!=day+" 09:00:00" or
            row["last_observed_timestamp"]!=day+" 13:30:00"):
        raise ValueError("Full normal 3241-row five-second index session not ready")
    return row


def ready_index_dates(state,days:list[str],now:datetime):
    eligible=[]
    for d in days:
        if d in state["spot"]:continue
        p=state["index_pending"].get(d)
        if p and (now-datetime.fromisoformat(p["last_checked_utc"]))<timedelta(hours=6):
            continue
        eligible.append(d)
    return eligible


def capped_market_requests(state,days,now,*,max_lead_days=2):
    """Keep the post-baseline spot source at most two sessions ahead of stock.

    A session with an empty stock response is still only a source-attempted
    candidate, NOT a validated full-market issuer-day PIT denominator.
    """
    full=sum(
        not v.get("review") and
        v.get("roster_sha")==digest(canon(state["codes"])) and
        len(v.get("completed",{}))==len(state["codes"])
        for v in state["stock_days"].values()
    )
    market=len(state["spot"])
    allowed=max(0,max_lead_days-max(0,market-full))
    return ready_index_dates(state,days,now)[:allowed]


def collect(out:Path,run_id:str,previous:Path|None=None,stock_base:Path|None=None,
            spot_base:Path|None=None,*,now:datetime|None=None,token:str|None=None,
            quota_reader=None,getter=None,sleeper=_time.sleep,max_calls:int=MAX_SOURCE_GETS,
            review_originals_dir: Path | None = None,
            through_date: date | None = None):
    if not run_id or out.exists() or not 0<=max_calls<=MAX_SOURCE_GETS:
        raise ValueError("Invalid run or overwrite/budget attempt")
    now=now or datetime.now(timezone.utc)
    state=load_state(previous,stock_base,spot_base)
    reconcile_unpriced_stock_replies(state, review_originals_dir)
    token=token if token is not None else os.getenv("FINMIND_API_TOKEN","")
    get=getter or http_get
    meter=quota_reader or spotbase.get_quota_usage
    last_eligible = latest_eligible(now)
    end_date = min(last_eligible, through_date) if through_date else last_eligible
    days=weekdays_after(BASELINE_END,end_date)
    out.mkdir(parents=True)
    for sub in ("batch/raw/spot","batch/raw/stock","state","qa"):
        (out/sub).mkdir(parents=True)
    entries=[];calls=0;checks=0;reason="NO_ELIGIBLE_NEW_TWSE_WEEKDAY_OR_FULLY_COLLECTED"
    usage=None
    def one(dataset,day,code=None):
        nonlocal calls, checks, reason,usage
        if calls>=max_calls:return None
        if calls%METER_EVERY==0:
            try:
                usage=meter(token)
                checks+=1
                n=usage["user_count"];lim=usage["api_request_limit"]
                # Polls consume an unknown number of quota units, count one.
                block=min(METER_EVERY,max_calls-calls)
                if (type(n) is not int or type(lim) is not int or n<0 or
                        lim<300 or n+block+1>min(600,lim)-RESERVE_REQUESTS):
                    reason="SHARED_TOKEN_QUOTA_RESERVED_STOP"
                    return None
            except Exception:
                reason="SHARED_TOKEN_USAGE_UNAVAILABLE_STOP"
                return None
        if calls: sleeper(SOURCE_PACE_SECONDS)
        calls+=1
        try:
            raw=get(dataset,day,code,token)
        except (RuntimeError,ValueError,OSError):
            reason="PROVIDER_OR_TRANSPORT_STOP_NO_RETRY"
            return None
        kind="spot" if dataset==SPOT_SOURCE else "stock"
        rel=(f"raw/spot/{day}.json" if kind=="spot" else f"raw/stock/{day}/{code}.json")
        p=out/"batch"/rel
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_bytes(raw)
        entries.append({"file":rel,"sha256":digest(raw),"dataset":dataset,"day":day,"code":code})
        return raw
    # Source date discovery first: one market day GET, then stock code batches.
    missing=capped_market_requests(state,days,now)
    first_market_budget=min(len(missing),max_calls//2) if state["codes"] else max_calls
    for d in missing[:first_market_budget]:
        if calls>=max_calls:break
        raw=one(SPOT_SOURCE,d)
        if raw is None:break
        try:
            x=validate_complete_spot(raw,d)
            state["spot"][d]={"raw_sha256":digest(raw),"close_1330_candidate":x["official_133000_close_candidate"],
                               "row_count":x["row_count"],"archive_run_id":run_id,
                               "official_TWSE_accepted":False}
            state["index_pending"].pop(d,None)
        except (ValueError,RuntimeError):
            # Absent or partial market source is UNKNOWN. Recheck after cooldown.
            state["index_pending"][d]={"last_checked_utc":now.isoformat(),
                                        "raw_sha256":digest(raw),"reason":"SOURCE_NOT_FULL_1330_CANDIDATE"}
            reason="INDEX_SOURCE_REVIEW_PENDING"
            # Keep going on later days, but never call stock for unknown day.
    # Stock backlog first by day: never request stock for unproven market day.
    for d in days:
        if d not in state["spot"]:continue
        day_state=state["stock_days"].setdefault(d,{"roster_sha":digest(canon(state["codes"])),"completed":{},"review":{}})
        if day_state.get("roster_sha")!=digest(canon(state["codes"])):
            reason="ROSTER_CHANGED_REQUIRES_REVIEW"
            break
        for code in state["codes"]:
            if code in day_state["completed"] or code in day_state["review"]:continue
            if calls>=max_calls:break
            raw=one(STOCK_SOURCE,d,code)
            if raw is None:break
            try:
                row=stock_parse(raw,code,d)
                day_state["completed"][code]={**row,"archive_run_id":run_id}
            except (ValueError,RuntimeError,TypeError):
                day_state["review"][code]={"raw_sha256":digest(raw),"archive_run_id":run_id}
                reason="STOCK_SOURCE_REVIEW_STOP"
                break
        if calls>=max_calls or day_state["review"] or reason in (
                "SHARED_TOKEN_QUOTA_RESERVED_STOP","SHARED_TOKEN_USAGE_UNAVAILABLE_STOP",
                "PROVIDER_OR_TRANSPORT_STOP_NO_RETRY","ROSTER_CHANGED_REQUIRES_REVIEW"):
            break
    # Unused stock half is free to index; if more market backlog exists, continue.
    if calls<max_calls and reason not in (
            "SHARED_TOKEN_QUOTA_RESERVED_STOP","SHARED_TOKEN_USAGE_UNAVAILABLE_STOP",
            "PROVIDER_OR_TRANSPORT_STOP_NO_RETRY","ROSTER_CHANGED_REQUIRES_REVIEW","STOCK_SOURCE_REVIEW_STOP"):
        for d in capped_market_requests(state,days,now):
            if calls>=max_calls:break
            raw=one(SPOT_SOURCE,d)
            if raw is None:break
            try:
                x=validate_complete_spot(raw,d)
                state["spot"][d]={"raw_sha256":digest(raw),"close_1330_candidate":x["official_133000_close_candidate"],
                                   "row_count":x["row_count"],"archive_run_id":run_id,
                                   "official_TWSE_accepted":False}
                state["index_pending"].pop(d,None)
            except (ValueError,RuntimeError):
                state["index_pending"][d]={"last_checked_utc":now.isoformat(),
                                            "raw_sha256":digest(raw),"reason":"SOURCE_NOT_FULL_1330_CANDIDATE"}
    market_days = set(days) & state["spot"].keys()
    market_count = len(market_days)
    unknown_market_days = sorted(set(days) & state["index_pending"].keys())
    stock_days = [state["stock_days"][day] for day in days if day in state["stock_days"]]
    stock_done = sum(len(day_state["completed"]) for day_state in stock_days)
    stock_unpriced = sum(
        reply["status"] == UNPRICED_STOCK_REPLY
        for day_state in stock_days
        for reply in day_state["completed"].values()
    )
    stock_zero_activity = sum(
        reply["status"] == ZERO_ACTIVITY_STOCK_REPLY
        for day_state in stock_days
        for reply in day_state["completed"].values()
    )
    stock_full=[d for d in days if d in state["stock_days"] and
                not state["stock_days"][d]["review"] and
                len(state["stock_days"][d]["completed"])==len(state["codes"])]
    # Report the actual reason BEFORE serializing QA.  A capped run with
    # hundreds of new requests was previously (mis)reported as
    # "NO_ELIGIBLE_NEW_TWSE_WEEKDAY_OR_FULLY_COLLECTED", misleading owners
    # into thinking the collector stalled or exhausted its source universe.
    if calls and reason=="NO_ELIGIBLE_NEW_TWSE_WEEKDAY_OR_FULLY_COLLECTED":
        reason=("BATCH_CALL_CAP_REACHED_WITH_PENDING_SOURCE"
                if calls>=max_calls else "NEW_SOURCE_CANDIDATES_ARCHIVED")
    # Calendar-align by *same day*, not wall clock of file creation.
    qa={"schema":SCHEMA,"run_id":run_id,"asof_utc":now.isoformat(),
        "candidate_weekdays_after_baseline":len(days),
        "source_through_date":through_date.isoformat() if through_date else None,
        "spot_1330_candidate_days":market_count,"stock_source_fully_attempted_days":len(stock_full),
        "stock_source_fully_attempted_dates":stock_full,"stock_code_source_replies":stock_done,
        "stock_unpriced_source_replies":stock_unpriced,
        "stock_zero_activity_source_replies":stock_zero_activity,
        "target_code_count":len(state["codes"]),"unpaired_market_days":sorted(market_days-set(stock_full)),
        "market_sessions_ahead_of_stock":max(0,market_count-len(stock_full)),
        "market_lead_limit":2,
        "index_unknown_dates":unknown_market_days,
        "new_source_requests":calls,"source_requests_by_type":{
            "spot":sum(x["dataset"]==SPOT_SOURCE for x in entries),
            "stock":sum(x["dataset"]==STOCK_SOURCE for x in entries)},
        "quota_checks":checks,"last_known_shared_quota":usage,"stop_reason":reason,
        "source_date_alignment_complete":len(stock_full)==len(days)==market_count and
                                           not unknown_market_days and
                                           (through_date is None or last_eligible >= through_date),
        "official_full_history_index_PIT_accepted":False,
        "ordinary_stock_issuer_day_PIT_accepted":False,
        "formal_E0_E4_market_filter_allowed":False,
        "all_originals_need_permanent_private_backup":True}
    state["batch_history"].append({"run_id":run_id,"when":now.isoformat(),
                                   "requests":calls,"state_sha_before_manifest":None})
    state["batch_history"]=state["batch_history"][-400:]
    (out/"state/state.json").write_bytes(canon(state))
    (out/"qa/progress.json").write_bytes(canon(qa))
    (out/"batch/manifest.json").write_bytes(canon({"schema":SCHEMA,"run_id":run_id,"entries":entries}))
    return qa


def verify(out:Path):
    state=json.loads((out/"state/state.json").read_bytes())
    qa=json.loads((out/"qa/progress.json").read_bytes())
    batch=json.loads((out/"batch/manifest.json").read_bytes())
    if not state["schema"]==qa["schema"]==batch["schema"]==SCHEMA:
        raise ValueError("Source scope misidentified")
    if len(batch["entries"])>MAX_SOURCE_GETS or qa["source_requests_by_type"]["spot"]+qa["source_requests_by_type"]["stock"]!=len(batch["entries"]):
        raise ValueError("Batch count mismatch")
    for item in batch["entries"]:
        raw=(out/"batch"/item["file"]).read_bytes()
        if digest(raw)!=item["sha256"]:raise ValueError("Original source SHA differs")
        if item["dataset"]==SPOT_SOURCE:
            if item["day"] in state["spot"] and state["spot"][item["day"]]["archive_run_id"]==qa["run_id"]:
                if validate_complete_spot(raw,item["day"])["original_raw_sha256"]!=item["sha256"]:
                    raise ValueError("Index source mismatch")
        elif item["dataset"]==STOCK_SOURCE:
            day=item["day"];code=item["code"]
            if code in state["stock_days"].get(day,{}).get("completed",{}) and state["stock_days"][day]["completed"][code]["archive_run_id"]==qa["run_id"]:
                replay = stock_parse(raw, code, day)
                saved = state["stock_days"][day]["completed"][code]
                if any(replay[k] != saved.get(k) for k in ("raw_sha256", "rows", "status")):
                    raise ValueError("Stock source mismatch")
        else:raise ValueError("Unexpected source dataset")
    assert qa["formal_E0_E4_market_filter_allowed"] is False
    return qa


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--run-id",required=False,default="")
    p.add_argument("--previous-state-zip",type=Path)
    p.add_argument("--stock-baseline-zip",type=Path)
    p.add_argument("--review-originals-dir", type=Path)
    p.add_argument("--spot-baseline-zip",type=Path)
    p.add_argument("--max-calls",type=int,default=MAX_SOURCE_GETS)
    p.add_argument("--through-date", type=date.fromisoformat)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),ensure_ascii=False));return
    print(json.dumps(collect(a.out,a.run_id,a.previous_state_zip,a.stock_baseline_zip,
        a.spot_baseline_zip,max_calls=a.max_calls,
        review_originals_dir=a.review_originals_dir,
        through_date=a.through_date),ensure_ascii=False))
if __name__=="__main__": main()
