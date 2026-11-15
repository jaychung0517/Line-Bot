"""One bounded FinMind FREE TAIEX spot 5-second historical close validation.

One known valid market T (2026-11-13). Does NOT download a 5-year series,
infer last quote from unsorted rows, convert total-return index to spot,
trade or trigger backtest. Original provider JSON is PRIVATE ONLY.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime,timezone
from pathlib import Path

ENDPOINT="https://api.finmindtrade.com/api/v4/data"
DATASET="TaiwanVariousIndicators5Seconds"
SOURCE_DAY="2026-11-13"
# Published general TAIEX SPOT close on official TWSE daily market information.
OFFICIAL_TWSE_PRICE_CLOSE=43675.12
SOURCE_CITATION="https://www.twse.com.tw/zh/trading/historical/fmtqik.html"
LIMIT_BYTES=6_000_000

def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def canonical(obj) -> bytes:
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")

def parse_original(raw: bytes, expected_sha: str)->dict:
    if sha(raw)!=expected_sha:
        raise ValueError("Original Free provider JSON SHA mismatch")
    if len(raw)>LIMIT_BYTES or not raw or raw.lstrip().startswith(b"<"):
        raise ValueError("Provider source bytes oversize, missing or HTML")
    obj=json.loads(raw)
    if obj.get("status")!=200 or not isinstance(obj.get("data"),list):
        raise ValueError("Provider Free dataset returned non-200 or invalid schema")
    if not obj["data"]:
        raise ValueError("Provider returned 0 price-index rows")
    prices={}
    for row in obj["data"]:
        if not isinstance(row,dict) or "TAIEX" not in row:
            raise ValueError("TAIEX spot field absent")
        d=row.get("date")
        if not isinstance(d,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}",d):
            raise ValueError("Unexpected 5-second index timestamp")
        if not d.startswith(SOURCE_DAY+" ") or d in prices:
            raise ValueError("Wrong trading day or duplicate original timestamp")
        value=float(row["TAIEX"])
        if not math.isfinite(value) or value<=0:
            raise ValueError("Bad reported index spot level")
        prices[d]=value
    last=max(prices)
    closing_time=last[-8:]
    # Do not presume the final observation is the daily official closing
    # auction. Require exact 13:30:00 and independent official price match.
    final_quote_usable=(closing_time=="13:30:00")
    close_matches=abs(prices[last]-OFFICIAL_TWSE_PRICE_CLOSE)<=0.02
    return {
      "schema":"FINMIND_FREE_TAIEX_SPOT_5S_ONE_DAY_ORIGINAL_SHA_V1",
      "source_day":SOURCE_DAY,
      "dataset":DATASET,
      "source_class":"SPOT_5SECOND_NOT_TOTAL_RETURN",
      "raw_response_sha256":expected_sha,
      "row_count":len(prices),
      "first_timestamp":min(prices),
      "last_timestamp":last,
      "last_quote":prices[last],
      "official_spot_close":OFFICIAL_TWSE_PRICE_CLOSE,
      "official_spot_reference":SOURCE_CITATION,
      "exact_133000_last_quote":final_quote_usable,
      "matches_independent_official_spot_close":close_matches,
      "single_day_source_probe_accepted":final_quote_usable and close_matches,
      "not_full_2022_2026_coverage":True,
      "all_other_days_unverified":True,
      "original_json_private_not_in_git":True,
    }

def download_once(token: str|None):
    params=urllib.parse.urlencode({"dataset":DATASET,"start_date":SOURCE_DAY})
    url=ENDPOINT+"?"+params
    headers={"Accept":"application/json","User-Agent":"OwnerPrivate-V13-TaiExSpot-Research/1.0"}
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(url,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=35) as r:
            status=r.status
            raw=r.read(LIMIT_BYTES+1)
    except urllib.error.HTTPError as e:
        # For any 402/403/429 stop immediately; absolutely NO retries.
        raise ValueError(f"Single allowed source request HTTP error {e.code}; no retry") from e
    if status!=200:
        raise ValueError(f"Single allowed source request returned {status}; no retry")
    if len(raw)>LIMIT_BYTES:
        raise ValueError("Single original 5-second source exceeds max bytes")
    return raw

def verify(root:Path):
    manifest=json.loads((root/"manifest.json").read_bytes())
    raw=(root/"original_FinMindFree_TAIEX_20261113_5s.json").read_bytes()
    actual=parse_original(raw,manifest["raw_response_sha256"])
    if actual!=manifest["derived"]:
        raise ValueError("Private source replay or manifest mismatch")
    return actual

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),ensure_ascii=False))
        return
    if a.out.exists():
        raise ValueError("Never overwrite historical original provider evidence")
    a.out.mkdir(parents=True,exist_ok=False)
    info={"retrieved_at_utc":datetime.now(timezone.utc).isoformat(),
          "https_endpoint":ENDPOINT,"only_one_GET":True,
          "provider_plan":"FinMind Free", "requested_day":SOURCE_DAY,
          "provider_dataset":DATASET,"original_private":True,
          "no_secret_saved":True}
    try:
        raw=download_once(os.getenv("FINMIND_API_TOKEN"))
        (a.out/"original_FinMindFree_TAIEX_20261113_5s.json").write_bytes(raw)
        info["raw_response_sha256"]=sha(raw)
        info["derived"]=parse_original(raw,sha(raw))
    except Exception as e:
        info["error_kind"]=type(e).__name__
        info["error"]="SOURCE_STOP_NO_RETRY"
        (a.out/"source_error.json").write_bytes(canonical(info))
        raise
    (a.out/"manifest.json").write_bytes(canonical(info))
    print(json.dumps(info["derived"],ensure_ascii=False))
    if not info["derived"]["single_day_source_probe_accepted"]:
        raise SystemExit("Price source not yet proven official closing quote; keep original QA only")

if __name__=="__main__":
    main()
