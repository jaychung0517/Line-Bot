"""Owner-private, restart-safe FinMind Free TAIEX spot 5s source collector.

Never scrapes TWSE historical pages. FinMind Free authorized API ONLY;
bounded requests, no HTTP 402/403/429 retry, original per-day JSON SHA
and raw private artifacts. This is SOURCE ACQUISITION not market-EMA research.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime,timezone
from pathlib import Path

from research_backtest.v13_finmind_free_taiex_5s_one_day_spot_probe import parse_original as verify_proof_day

SCHEMA="TAIEX_SPOT_FINMIND_FREE_5S_202109_202611_PRIVATE_SOURCE_V1"
START="2021-09-01"
END="2026-11-13"
DATASET="TaiwanVariousIndicators5Seconds"
ENDPOINT="https://api.finmindtrade.com/api/v4/data"
CALENDAR_RAW_SHA="80002d306cba5b7d75c2a5c292a0906b5505e461e81480c1452e44d4ea8b9c8e"
PILOT_DATES=("2022-01-03","2023-01-03","2024-01-02","2025-01-02","2026-11-13")
MAX_CALLS=175
MAX_SINGLE_RESPONSE=3_000_000
PACE_SECONDS=1.5

def sha(b): return hashlib.sha256(b).hexdigest()

def canon(v):
    return (json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()

def calendar_from_verified_zip(path:Path)->list[str]:
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None or "raw/01_trading_dates.json" not in z.namelist():
            raise ValueError("Prior private trading-calendar original archive invalid")
        raw=z.read("raw/01_trading_dates.json")
    if sha(raw)!=CALENDAR_RAW_SHA:
        raise ValueError("Original FinMind trading dates SHA does not match")
    obj=json.loads(raw)
    if obj.get("status")!=200 or not isinstance(obj.get("data"),list):
        raise ValueError("TradingDate original source schema invalid")
    ds=[v["date"] for v in obj["data"]]
    if len(ds)!=len(set(ds)):
        raise ValueError("TradingDate duplicate date")
    result=sorted(d for d in ds if START<=d<=END)
    if len(result)<1200 or any(d not in result for d in PILOT_DATES):
        raise ValueError("Required 2021 warmup / 2022–2026 trading-date coverage absent")
    return result

def new_state(days):
    return {
        "schema":SCHEMA,"start":START,"end":END,"calendar_sha256":CALENDAR_RAW_SHA,
        "calendar_date_count":len(days),"pilot_verified":False,
        "completed":{},"review_required":{},
        "source_permissions":"FINMIND_FREE_OWNER_PRIVATE_NONCOMMERCIAL",
        "not_official_spot_historical_full_certification":True,
    }

def prior_state(path:Path|None,days):
    if path is None:
        return new_state(days)
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None or z.namelist()!=["state.json"]:
            raise ValueError("Not the isolated TAIEX cumulative state artifact")
        obj=json.loads(z.read("state.json"))
    if (obj.get("schema")!=SCHEMA or obj.get("calendar_sha256")!=CALENDAR_RAW_SHA or
        obj.get("calendar_date_count")!=len(days) or obj.get("start")!=START or
        obj.get("end")!=END):
        raise ValueError("Historical 5s source checkpoint schema/window mismatch")
    allowed=set(days)
    if any(d not in allowed for d in obj["completed"]) or any(d not in allowed for d in obj["review_required"]):
        raise ValueError("Checkpoint has dates outside original calendar")
    if set(obj["completed"]) & set(obj["review_required"]):
        raise ValueError("Completed/review dates overlap")
    return obj

def parse_day(raw:bytes,day:str)->dict:
    if not raw or len(raw)>MAX_SINGLE_RESPONSE or raw[:1]==b"<":
        raise ValueError("Original source empty, oversized, or HTML")
    obj=json.loads(raw)
    if obj.get("status")!=200 or not isinstance(obj.get("data"),list):
        if str(obj.get("status")) in {"402","403","429"}:
            raise RuntimeError("Provider quota/permission response: STOP, no retry")
        raise ValueError("Original provider status/data invalid")
    values={}
    for row in obj["data"]:
        if not isinstance(row,dict) or "date" not in row or "TAIEX" not in row:
            raise ValueError("FinMind source does not contain spot index+timestamp")
        ts=row["date"]
        if not isinstance(ts,str) or not ts.startswith(day+" ") or ts in values:
            raise ValueError("Duplicate or wrong-date 5-second source timestamp")
        try:
            level=float(row["TAIEX"])
        except (ValueError,TypeError) as e:
            raise ValueError("Non-numeric reported price index") from e
        if not 0<level<100000 or not level==level:
            raise ValueError("Nonfinite/out-of-range price index")
        values[ts]=level
    last=day+" 13:30:00"
    if last not in values:
        raise ValueError("Official TAIEX 13:30 close anchor missing in 5s source")
    # Original complete 13:30 quote is candidate; official-year crosschecking
    # still required, so DO NOT label all dates official-price verified.
    if day=="2026-11-13" and abs(values[last]-43675.12)>0.02:
        raise ValueError("Known independent TWSE 2026-11-13 close mismatch")
    return {"source_day":day,"original_raw_sha256":sha(raw),"row_count":len(values),
            "first_observed_timestamp":min(values),"last_observed_timestamp":max(values),
            "official_133000_close_candidate":values[last],
            "is_official_whole_history_certified":False}

def get_single_day(day,token):
    url=ENDPOINT+"?"+urllib.parse.urlencode({"dataset":DATASET,"start_date":day})
    hdr={"Accept":"application/json","User-Agent":"Owner-V13-Private-TAIEX-Spot5s-SourceArchive/1.0"}
    if token:hdr["Authorization"]="Bearer "+token
    req=urllib.request.Request(url,headers=hdr)
    try:
        with urllib.request.urlopen(req,timeout=45) as f:
            if f.status!=200:
                raise RuntimeError(f"FinMind non200 source HTTP{f.status}; no retry")
            raw=f.read(MAX_SINGLE_RESPONSE+1)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"FinMind source HTTP{e.code}; STOP no retry") from e
    if len(raw)>MAX_SINGLE_RESPONSE:
        raise ValueError("Original index source single-day exceeds byte cap")
    return raw

def collect(calendar_zip:Path,prior_zip:Path|None,out:Path,run_id:str,
            *,pilot:bool=False,max_calls:int=MAX_CALLS,
            getter=get_single_day,sleeper=time.sleep,token=None):
    if not run_id or max_calls<0 or max_calls>MAX_CALLS or out.exists():
        raise ValueError("Invalid run, bounded call cap, or would overwrite source")
    days=calendar_from_verified_zip(calendar_zip)
    state=prior_state(prior_zip,days)
    if not pilot and not state["pilot_verified"]:
        raise ValueError("Historical full collection blocked until 5-year pilot passes")
    selected=([d for d in PILOT_DATES if d in days] if pilot else days)
    selected=[d for d in selected if d not in state["completed"] and d not in state["review_required"]]
    out.mkdir(parents=True,exist_ok=False)
    for sub in ("batch/raw","state","qa"):
        (out/sub).mkdir(parents=True,exist_ok=True)
    done=0;stopped="MAX_BOUNDED_CALLS_REACHED" if selected else "SOURCE_ALREADY_COMPLETE"
    entries=[]
    for day in selected[:max_calls]:
        if done:
            sleeper(PACE_SECONDS)
        done+=1
        try:
            raw=getter(day,token if token is not None else os.getenv("FINMIND_API_TOKEN",""))
        except (RuntimeError,urllib.error.URLError,TimeoutError,OSError):
            stopped="PROVIDER_UNAVAILABLE_OR_QUOTA_STOP_NO_RETRY"
            break
        filename=f"raw/{day}.json"
        (out/"batch"/filename).write_bytes(raw)
        try:
            row=parse_day(raw,day)
            row["source_archive_run_id"]=run_id
            state["completed"][day]=row
            entries.append({"path":filename,"status":"ACCEPTED_1330_CANDIDATE","sha256":sha(raw)})
        except (ValueError,RuntimeError) as e:
            state["review_required"][day]={"error_type":type(e).__name__,
                                            "raw_sha256":sha(raw),"source_archive_run_id":run_id}
            entries.append({"path":filename,"status":"SOURCE_REVIEW_REQUIRED","sha256":sha(raw)})
            # Stop rather than silently proceeding if source schema is not stable.
            stopped="SOURCE_REVIEW_REQUIRED_STOP_NO_RETRY"
            break
    else:
        if len(selected)<=max_calls:stopped="BATCH_SELECTION_COMPLETE"
    if pilot:
        state["pilot_verified"]=all(d in state["completed"] for d in PILOT_DATES)
        if not state["pilot_verified"] and stopped=="BATCH_SELECTION_COMPLETE":
            stopped="PILOT_INCOMPLETE_CANNOT_START_5YEAR_BATCHES"
    state["last_run_id"]=run_id
    state["updated_at_utc"]=datetime.now(timezone.utc).isoformat()
    (out/"batch/manifest.json").write_bytes(canon({"schema":SCHEMA,"run_id":run_id,
        "entries":entries,"batch_original_responses":done,
        "originals_are_private_provider_data":True}))
    (out/"state/state.json").write_bytes(canon(state))
    qa={"schema":SCHEMA,"run_id":run_id,"pilot":pilot,"pilot_verified":state["pilot_verified"],
        "new_api_calls":done,"stop_reason":stopped,
        "completed_candidate_days":len(state["completed"]),
        "review_required_days":len(state["review_required"]),
        "candidate_calendar_days":len(days),
        "remaining_unrequested":len(days)-len(state["completed"])-len(state["review_required"]),
        "all_official_spot_history_validated":False,
        "not_ready_for_market_filter_performance":True}
    (out/"qa/source_progress.json").write_bytes(canon(qa))
    return qa

def verify(out:Path):
    state=json.loads((out/"state/state.json").read_bytes())
    batch=json.loads((out/"batch/manifest.json").read_bytes())
    qa=json.loads((out/"qa/source_progress.json").read_bytes())
    if state["schema"]!=SCHEMA or batch["schema"]!=SCHEMA or qa["schema"]!=SCHEMA:
        raise ValueError("Source archive/QA schema collision")
    if qa["completed_candidate_days"]!=len(state["completed"]) or \
            qa["review_required_days"]!=len(state["review_required"]):
        raise ValueError("Cumulative checkpoint/QA inconsistent")
    for e in batch["entries"]:
        raw=(out/"batch"/e["path"]).read_bytes()
        if sha(raw)!=e["sha256"]:
            raise ValueError("Original daily 5-second JSON SHA mismatch")
        day=Path(e["path"]).stem
        if e["status"]=="ACCEPTED_1330_CANDIDATE":
            row=parse_day(raw,day)
            if row["original_raw_sha256"]!=state["completed"][day]["original_raw_sha256"]:
                raise ValueError("Cumulative index source candidate mismatch")
        elif e["status"]!="SOURCE_REVIEW_REQUIRED":
            raise ValueError("Unknown raw response review state")
    return qa

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--calendar-zip",type=Path)
    p.add_argument("--previous-state-zip",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--run-id",default="")
    p.add_argument("--max-calls",type=int,default=MAX_CALLS)
    p.add_argument("--pilot",action="store_true")
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),ensure_ascii=False));return
    if not a.calendar_zip:raise ValueError("Private original calendar ZIP required")
    print(json.dumps(collect(a.calendar_zip,a.previous_state_zip,a.out,a.run_id,
            pilot=a.pilot,max_calls=a.max_calls),ensure_ascii=False))

if __name__=="__main__":
    main()
