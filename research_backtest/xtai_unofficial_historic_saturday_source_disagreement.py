"""APACHE-2.0 XTAI unofficial candidate calendar vs PINNED historic provider days.

EXPOST quality audit. Crucially, published software calendar XTAI is NOT a
validated historical TWSE/TPEx actual open-session record. 2006–2018 make-up
Saturday trading can be omitted by a conventional holiday-rule calendar.
Even observed original provider price/volume on a code/day does not prove
historic legal ordinary-share status, per-date broker fill or TPEx venue.

No new TWSE/TPEx/FinMind/market HTTP. SHA-pinned original privately archived
16-code provider RAW rows and two licensed official CURRENT 2026 index sources.
Only derived date/count disagreement stats emitted privately.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path


PRICE_SHA = "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
INDEX_SHA = "e58e633edba44d6c38bebe35eb38660617f7d374dfd4622fc41fbb8b3a649c92"
EXPECTED_XCALS = "4.13.1"
LICENSE = "Apache-2.0"
LICENSE_URL = "https://github.com/gerrymanoim/exchange_calendars/blob/master/LICENSE"
SOURCE = "https://github.com/gerrymanoim/exchange_calendars/blob/master/exchange_calendars/exchange_calendar_xtai.py"
QUALITY = "CANDIDATE_SESSION_ONLY_NEVER_AN_INDEPENDENT_OFFICIAL_CERTIFICATE"
CALSTART = date(2006,1,1)
CALEND = date(2025,12,31)
OFFICIAL_NINE = tuple(
    "2026-11-"+str(n).zfill(2) for n in (2,3,4,5,6,9,10,11,12))
KNOWN_CASE = "2006-10-14"
CODE_FIELDS = (
    "date","weekday","source_stock_code_episode_count",
    "source_code_episode_ids","xtai_candidate_classification",
    "independent_official_historical_venue_open_verified",
    "independent_issuer_day_PIT_and_actual_execution_verified",
)
YEAR_FIELDS=("year","xtai_candidate_open_day_count",
             "raw_source_distinct_index_days","raw_source_episodes",
             "raw_source_distinct_unmatched_calendar_days",
             "raw_source_unmatched_episode_rows",
             "candidate_fully_official_market_calendar_verified")

def sha(b:bytes)->str:
    return hashlib.sha256(b).hexdigest()

def canon(obj)->bytes:
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf8")

def archive(blob:bytes,expected:str)->dict[str,bytes]:
    if sha(blob)!=expected:
        raise ValueError("Original historic private source ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip() is not None or len(z.namelist())!=len(set(z.namelist())):
            raise ValueError("Original archived ZIP CRC/duplicate name failure")
        return {name:z.read(name) for name in z.namelist()}

def inner(root:dict,entry:dict)->bytes:
    path=entry["path"]
    b=root.get(path)
    if b is None or sha(b)!=entry["sha256"] or len(b)!=entry["bytes"]:
        raise ValueError("Historic private original stock source inner SHA/length drift")
    return b

def original_raw_dates(source:bytes)->dict:
    r=archive(source,PRICE_SHA)
    m=json.loads(r["manifest.json"])
    if (len(m["quality"])!=16 or
        m["summary"]["total_source_rows"]!=26580 or
        m["summary"]["valid_price_bars"]!=26363 or
        m["summary"]["red_2x_signal_days_after_500_bars"]!=2232):
        raise ValueError("Original frozen 16-code research denominator changed")
    stock_days={}
    counts=Counter()
    for q in m["quality"]:
        code=q["stock_id"]
        if code in stock_days:raise ValueError("Duplicate original source code episode")
        obs=json.loads(inner(r,q["provider_source"]))
        if len(obs)!=q["raw_rows"]:
            raise ValueError("Original 16-code provider RAW source row count drift")
        dates=[]
        for row in obs:
            d=date.fromisoformat(row["date"])
            if row["stock_id"]!=code:
                raise ValueError("Historical original issuer source code wrong")
            if dates and dates[-1]>=d:
                raise ValueError("Original provider stock/date chronology corrupted")
            dates.append(d)
            counts["all_source_rows"]+=1
        filtered=[d for d in dates if CALSTART<=d<=CALEND]
        stock_days[code]=filtered
    if counts["all_source_rows"]!=26580:
        raise ValueError("Original archived provider source total row count drift")
    return stock_days

def candidate_calendar():
    # Import only in the real standalone research workflow. Generic PR CI
    # executes synthetic tests without installing the extra market dependency.
    import exchange_calendars as xcals
    if xcals.__version__!=EXPECTED_XCALS:
        raise ValueError("Reference calendar package version changed, must re-preregister")
    # XTAI is an open-source EXCHANGE CALENDAR RULE SET, not the stock
    # exchange's certified daily actual TWSE/TPEx session tape.
    c=xcals.get_calendar("XTAI",start=CALSTART.isoformat(),end="2026-11-13")
    days={t.date() for t in c.sessions}
    sample={d for d in days if CALSTART<=d<=CALEND}
    if len(sample)!=4900:
        raise ValueError("XTAI generated historical candidate count/source implementation drift")
    return days,sample

def official_current_dates(source:bytes)->dict[str,set[str]]:
    r=archive(source,INDEX_SHA)
    m=json.loads(r["manifest.json"])
    if (m["schema"]!="TW_TWSE_TPEX_OGD_INDEX_ONLY_DATED_SOURCE_COVERAGE_V1"
        or m["max_possible_source_GETs"]!=2
        or len(m["per_source_coverage"])!=2):
        raise ValueError("Current licensed OGD original index evidence manifest changed")
    found={}
    for x in m["per_source_coverage"]:
        if (x["coverage_state"]!="PARSED_ORIGINAL_INDEX_DATED_OBSERVATIONS_ONLY"
            or x["http_status"]!=200 or x["venue"] not in ("TWSE","TPEX")):
            raise ValueError("Previously official 2026 index source unavailable or changed")
        path=x["original_source_path"]
        b=r.get(path)
        if b is None or sha(b)!=x["original_sha256"] or len(b)!=x["original_bytes"]:
            raise ValueError("Original OGD daily index response SHA mismatch")
        from research_backtest.ogd_licensed_twse_tpex_historic_index_coverage import (
            SOURCES,headers_and_rows,coverage,
        )
        definition=next((q for q in SOURCES if q["venue"]==x["venue"]),None)
        if (definition is None or x["dataset_page"]!=definition["dataset_page"]
            or x["original_resource_url"]!=definition["resource"]
            or coverage(b,definition)!=x["coverage"]):
            raise ValueError("Underlying government indexed source license/scope changed")
        days={q["day"] for q in headers_and_rows(b,definition)}
        if days!=set(OFFICIAL_NINE):
            raise ValueError("Previous official original TWSE/TPEx latest nine dates drifted")
        found[x["venue"]]=days
    if set(found)!={"TWSE","TPEX"}:
        raise ValueError("Both original issuer-independent index venues required")
    return found

def csv_blob(fields,rows)->bytes:
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return f.getvalue().encode("utf8")

def compute(price_zip:bytes,index_zip:bytes)->dict[str,bytes]:
    stocks=original_raw_dates(price_zip)
    indexdays=official_current_dates(index_zip)
    cal,period=candidate_calendar()
    all_days=defaultdict(set)
    years=defaultdict(set)
    for code,dates in stocks.items():
        for d in dates:
            all_days[d].add(code)
            years[d.year].add(code)
    conflicts=[]
    for d in sorted(all_days):
        if d not in period:
            conflicts.append({
                "date":d.isoformat(),"weekday":d.strftime("%A"),
                "source_stock_code_episode_count":len(all_days[d]),
                "source_code_episode_ids":"|".join(sorted(all_days[d])),
                "xtai_candidate_classification":"XTAI_SAYS_CLOSED_BUT_PRIVATE_RAW_STOCK_DAY_OBSERVED",
                "independent_official_historical_venue_open_verified":False,
                "independent_issuer_day_PIT_and_actual_execution_verified":False,
            })
    if (len(conflicts)!=23 or sum(x["source_stock_code_episode_count"] for x in conflicts)!=140
        or any(x["weekday"]!="Saturday" for x in conflicts)
        or not any(x["date"]==KNOWN_CASE for x in conflicts)):
        raise ValueError("The precise 23 historical Saturdays and 140 source-code observations did not replay")
    annually=[]
    for yr in range(2006,2026):
        cand=sum(s.year==yr for s in period)
        source_dates={d for d in all_days if d.year==yr}
        unmatched={d for d in source_dates if d not in period}
        annually.append({
            "year":yr,"xtai_candidate_open_day_count":cand,
            "raw_source_distinct_index_days":len(source_dates),
            "raw_source_episodes":len(years[yr]),
            "raw_source_distinct_unmatched_calendar_days":len(unmatched),
            "raw_source_unmatched_episode_rows":sum(len(all_days[d]) for d in unmatched),
            "candidate_fully_official_market_calendar_verified":False,
        })
    if sum(x["xtai_candidate_open_day_count"] for x in annually)!=4900:
        raise ValueError("XTAI candidate open session annual aggregation drift")
    if sum(x["raw_source_unmatched_episode_rows"] for x in annually)!=140:
        raise ValueError("History vendor observed out-of-calendar count drift")
    # Current official reports validate ONLY the small 2026 window, NOT
    # the historic 2006–25 Saturdays or complete market-day coverage.
    reference={"TWSE":sorted(indexdays["TWSE"]),
               "TPEX":sorted(indexdays["TPEX"])}
    confirmed={venue:sum(date.fromisoformat(x) in cal for x in ds)
               for venue,ds in indexdays.items()}
    if confirmed!={"TWSE":9,"TPEX":9}:
        raise ValueError("Even small 2026 source-specific current index days disagree with XTAI")
    a=csv_blob(YEAR_FIELDS,annually)
    b=csv_blob(CODE_FIELDS,conflicts)
    meta={
        "schema_version":1,
        "state":"UNOFFICIAL_XTAI_REFERENCE_HISTORICAL_SATURDAY_MISMATCH_QA_ONLY",
        "reference_library":"exchange_calendars",
        "reference_calendar":"XTAI",
        "reference_library_version":EXPECTED_XCALS,
        "reference_license":LICENSE,
        "reference_license_url":LICENSE_URL,
        "reference_source_code_url":SOURCE,
        "reference_is_community_rules_NOT_exchange_certified":True,
        "original_private_16_provider_price_zip_sha256":PRICE_SHA,
        "original_licensed_two_government_2026_index_zip_sha256":INDEX_SHA,
        "source_original_16_code_stocks":len(stocks),
        "source_original_16_code_volume_signals_UNCHANGED":2232,
        "original_provider_stock_day_rows_in_2006_2025":sum(map(len,stocks.values())),
        "unofficial_XTAI_2006_2025_candidate_open_days":4900,
        "unique_private_source_days_not_in_XTAI_candidate":23,
        "private_source_stock_episode_days_not_in_candidate":140,
        "ALL_23_mismatch_dates_are_saturdays":True,
        "2006_10_14_regulator_announcement_reproduced_by_third_party_NOT_authenticated_original_notice":True,
        "original_2026_index_observed_calendar_days_by_venue":reference,
        "original_2026_index_days_matching_XTAI_by_venue":confirmed,
        "2026_nine_of_nine_match_does_NOT_validate_2006_2025":True,
        "no_historic_TWSE_or_TPEX_complete_venue_open_closed_calendar_certified":True,
        "historical_makeup_Saturdays_not_automatically_registered_as_official_open":True,
        "TPEx_venue_independent_calendar_and_issuer_day_PIT_NOT_verified":True,
        "historical_Tclose_publication_and_executable_orders_NOT_verified":True,
        "no_real_or_synthetic_fills_and_no_PnL":True,
        "NO_market_data_website_or_FinMind_HTTP":True,
        "finmind_free_original_16_source_private_NONCOMMERCIAL":True,
        "annual_csv_sha256":sha(a),"annual_csv_bytes":len(a),
        "conflicts_csv_sha256":sha(b),"conflicts_csv_bytes":len(b),
    }
    return {
        "unofficial_XTAI_2006_2025_candidate_yearly_counts.csv":a,
        "23_historic_source_observed_non_XTAI_saturdays_PRIVATE.csv":b,
        "manifest.json":canon(meta),
        "quality_gate.json":canon({
            "status":"STOP_REVIEW_REQUIRED",
            "source_historical_calendar_23_mismatches_need_OFFICIAL_resolution":True,
            "not_authorized_to_promote_XTAI_to_verified_market_session":True,
            "original_16_source_volume_signals_or_controls_unchanged":True,
            "market_PIT_executable_strategy_aftercost_OOS_NOT_proven":True,
        }),
    }

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original-private-16-zip",type=Path,required=True)
    p.add_argument("--original-official-index-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    out=compute(a.original_private_16_zip.read_bytes(),
                a.original_official_index_zip.read_bytes())
    if a.verify:
        for name,b in out.items():
            f=a.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=b:
                raise ValueError("Independent calendar-candidate source audit bytes disagree: "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,b in out.items(): (a.out/name).write_bytes(b)
    m=json.loads(out["manifest.json"])
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED",
        "unofficial_XTAI_candidate_days":m["unofficial_XTAI_2006_2025_candidate_open_days"],
        "missed_historical_saturdays":m["unique_private_source_days_not_in_XTAI_candidate"],
        "private_raw_stock_days_on_missed_saturdays":m["private_source_stock_episode_days_not_in_candidate"],
        "current_official_TWSE_TPEX_small_sample_matches":m["original_2026_index_days_matching_XTAI_by_venue"],
        "all_markets_historic_session_PIT_eligible":False,
        "verified":a.verify,
    },ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()
