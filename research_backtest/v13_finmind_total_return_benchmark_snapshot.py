"""V1.3 two-call FinMind Free TotalReturnIndex source (PRIVATE, NONCOMMERCIAL).

The TAIEX/TPEx data IDs for TaiwanStockTotalReturnIndex are
DISTRIBUTION-ADJUSTED index levels, NOT TWSE/TPEx spot close.
This script never fetches stock OHLCV or makes broker trades.
"""
from __future__ import annotations
import argparse,hashlib,json,math,os,urllib.request,urllib.parse,urllib.error
from datetime import datetime,timezone,date
from pathlib import Path

DATASET="TaiwanStockTotalReturnIndex"
ENDPOINT="https://api.finmindtrade.com/api/v4/data"
PERIOD=("2025-09-01","2026-11-13")
VENUES={"TWSE":"TAIEX","TPEX":"TPEx"}
SCHEMA="TW_V13_FINMIND_FREE_TOTAL_RETURN_BENCHMARK_2025_09_2026_11_V1"
MAX_BYTES=2500000

def sha(b):return hashlib.sha256(b).hexdigest()

def source_url(data_id):
    if data_id not in VENUES.values():raise ValueError("Unapproved total-return index code")
    return ENDPOINT+"?"+urllib.parse.urlencode({
        "dataset":DATASET,"data_id":data_id,
        "start_date":PERIOD[0],"end_date":PERIOD[1]})

def validate(raw,venue):
    if venue not in VENUES:raise ValueError("Wrong venue")
    if not raw or len(raw)>MAX_BYTES:raise ValueError("Empty or oversize Free source")
    obj=json.loads(raw.decode("utf8"))
    if not isinstance(obj,dict) or obj.get("status")!=200 or not isinstance(obj.get("data"),list):
        raise ValueError("Provider denied or schema not approved")
    rows=obj["data"];dates=[]
    for r in rows:
        if not isinstance(r,dict) or r.get("stock_id")!=VENUES[venue]:
            raise ValueError("Wrong provider market index ID")
        day=str(r.get("date",""))
        if not (len(day)==10 and day[4]=="-" and day[7]=="-" and PERIOD[0]<=day<=PERIOD[1]):
            raise ValueError("Index quote date outside bounded request")
        date.fromisoformat(day)
        v=float(r["price"])
        if not math.isfinite(v) or v<=0:raise ValueError("Invalid total-return index level")
        dates.append(day)
    if len(dates)!=len(set(dates)):raise ValueError("Duplicate index date")
    return {
        "total_return_index_not_spot_index":True,
        "provider_data_id":VENUES[venue],"rows":len(rows),
        "earliest":min(dates) if dates else None,
        "latest":max(dates) if dates else None,
        "asof_2026_11_13_source_available":"2026-11-13" in dates,
        "historic_issuer_PIT_and_broker_fill_verified":False}

def fetch(venue,token,opener=urllib.request.urlopen):
    u=source_url(VENUES[venue])
    headers={"Accept":"application/json","User-Agent":"V13MarketTRAsOfSourceVerifier/1.0"}
    if token:headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(u,headers=headers)
    try:
        with opener(req,timeout=32) as response:
            if response.geturl()!=u:raise ValueError("Provider redirected")
            raw=response.read(MAX_BYTES+1)
    except urllib.error.HTTPError as e:
        raise ValueError("Provider HTTP "+str(e.code)+"; STOP, no retry") from e
    if len(raw)>MAX_BYTES:raise ValueError("Provider response exceeds allowed size")
    return raw

def produce(out,token="",downloader=fetch):
    if out.exists():raise FileExistsError("Never overwrite source snapshots")
    out.mkdir(parents=True);(out/"original").mkdir()
    sources=[];stopped=False
    for venue in ("TWSE","TPEX"):
        if stopped:break
        try:
            raw=downloader(venue,token)
            name="original/"+venue+"_total_return_index_raw.json"
            (out/name).write_bytes(raw)
            sources.append(dict(venue=venue,source=source_url(VENUES[venue]),
                raw_file=name,raw_sha256=sha(raw),raw_bytes=len(raw),
                state="VALIDATED",observed=validate(raw,venue)))
        except (ValueError,TimeoutError,OSError) as e:
            stopped=True
            sources.append(dict(venue=venue,source=source_url(VENUES[venue]),
                raw_file=None,state="SOURCE_FAILED_STOP_NO_RETRY",
                error_type=type(e).__name__))
    result=dict(schema=SCHEMA,dataset=DATASET,window=PERIOD,
        provider="FinMind Free PRIVATE NONCOMMERCIAL",
        source_retrieved_utc=datetime.now(timezone.utc).isoformat(),
        token_used=bool(token),at_most_two_provider_requests=True,
        sources=sources,
        source_market_kind="TOTAL_RETURN_INDEX_INCLUDES_DISTRIBUTIONS_NOT_PRICE_INDEX",
        market_regime_2025_2026_completely_verified=False,
        market_index_asof_T_price_regime_claim_allowed=False,
        no_formal_aftercost_R_or_true_fills_claim=True)
    (out/"manifest.json").write_text(
        json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf8")
    verify(out)
    return result

def verify(out):
    m=json.loads((out/"manifest.json").read_text(encoding="utf8"))
    if m["schema"]!=SCHEMA or m["window"]!=list(PERIOD) or m["dataset"]!=DATASET:
        raise ValueError("Manifest scope changed")
    venues=[x["venue"] for x in m["sources"]]
    if venues not in (["TWSE","TPEX"],["TWSE"]):raise ValueError("Unexpected source sequence")
    verified={}
    for s in m["sources"]:
        venue=s["venue"]
        if s["source"]!=source_url(VENUES[venue]):raise ValueError("Request identity changed")
        if s["state"]!="VALIDATED":continue
        p=out/s["raw_file"]
        if p.is_symlink():raise ValueError("Symlink forbidden")
        b=p.read_bytes()
        if sha(b)!=s["raw_sha256"] or len(b)!=s["raw_bytes"] or validate(b,venue)!=s["observed"]:
            raise ValueError("Private original benchmark SHA or schema changed")
        verified[venue]=s["observed"]
    return {"sha_verified":True,"venues":verified,
            "complete_both_venues":len(verified)==2,
            "source_status":"PRIVATE_SOURCE_ONLY_NO_FORMAL_STRATEGY"}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    print(json.dumps(verify(a.out) if a.verify else
        produce(a.out,os.environ.get("FINMIND_API_TOKEN","").strip()),
        ensure_ascii=False,sort_keys=True))
