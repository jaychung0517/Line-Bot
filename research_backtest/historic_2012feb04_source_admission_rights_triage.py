"""FSC Feb 2012 bulletin and original source-event Saturday evidence inbox.

Read-only OFFLINE primary/secondary source citation adjudication, not market
HTTP, not actual venue OPEN confirmation, and not a profit backtest. The
prior pinned private derived 2232-event/23-Saturday artifact provides precise
date priority, 9 earlier affected T events and 2 Saturday T anchors. This
source-evidence stage links authoritative public bulletin citations but does
NOT auto-download a TWSE month history endpoint: the main TWSE/TPEx site terms
prohibit automated content downloads without consent, except separately
authorized OGD releases; OGD11755 default has only 9 current days.

No direct first-party 2012 date-specific original exchange daily-index body
and SHA, nor independent TPEx venue status, nor legal issuer/fill evidence is
present. Thus every date remains NOT_VERIFIED under PR #92's admission gate.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

STUDY_ZIP_SHA="c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
STUDY_PRIOR_GH_ARTIFACT=13993494627
SCHEMA="SINGLE_2012_FEB04_FSC_PRIMARY_WORKDAY_SECONDARY_TWSE_TRADING_LEAD_NOT_VERIFIED_V1"
PRIOR_FILE="23_original_saturday_date_official_evidence_priority_PRIVATE.csv"
DAY="2012-02-04"
FSC_DOC="https://www.fsc.gov.tw/fckdowndoc?file=%2FNewsletter_92_from_SFB_of_FSC%2C_TAIWAN%28_R_O_C_%29.pdf&flag=doc"
TWSE_TERMS="https://www.twse.com.tw/zh/terms/use.html"
TPEX_TERMS="https://www.tpex.org.tw/zh-tw/gtsm_disclaimer.html?l=zh-tw"
SECONDARY_TRADING_2012="https://n.yam.com/Article/20121222079973"
SECONDARY_PREANNOUNCEMENT_2012="https://www.chinanews.com/tw/2012/01-09/3590500.shtml"
OTHER_OFFICIAL_INDEX_EXAMPLE="https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?date=20121201&response=html"
EVIDENCE_STATUS="FIRST_PARTY_FSC_MARKET_WORKDAY_AND_SECONDARY_REAL_TWSE_TRADING_NOT_SOURCE_ADMITTED"
NOT_VERIFIED="NOT_VERIFIED"
FIELDS=(
    "disputed_day","source_priority_rank",
    "original_prior_issuer_code_day_count",
    "impacted_prior_event_T_any_horizon",
    "original_event_T_on_this_saturday",
    "preregistered_primary_source_discovery_tier",
    "TWSE_market_date_OPEN_admitted_under_original_SHA_proof",
    "TPEX_market_date_OPEN_admitted_under_independent_source_proof",
    "full_issuer_ordinary_PIT_order_fill_verified",
    "bulk_history_automatic_download_authorized",
)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def canonical(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf8")

def prior_zip(raw):
    if sha(raw)!=STUDY_ZIP_SHA:
        raise ValueError("Original prior 2232-event source study ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() is not None or len(set(z.namelist()))!=len(z.namelist()):
            raise ValueError("Original source artifact has corrupt CRC or duplicate members")
        expected={
            "manifest.json",PRIOR_FILE,
            "original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv",
            "quality_gate.json",
        }
        if set(z.namelist())!=expected:
            raise ValueError("Original previous source artifact member list changed")
        return {k:z.read(k) for k in expected}

def evidence_register(original):
    zipped=prior_zip(original)
    m=json.loads(zipped["manifest.json"])
    if (m["schema"]!="UNOFFICIAL_XTAI_23_SATURDAY_2232_SOURCE_SIGNAL_HORIZON_SENSITIVITY_ONLY" or
        m["count_summary"]["original_2232_event_Ts"]!=2232 or
        m["count_summary"]["total_distinct_original_events_with_shift_or_weekend_anchor"]!=72 or
        m["count_summary"]["original_23_saturday_stock_day_rows"]!=140):
        raise ValueError("Original prior source event population or date-impact count changed")
    raw=zipped[PRIOR_FILE]
    if sha(raw)!=m["ranked_date_csv_sha256"] or len(raw)!=m["ranked_date_csv_bytes"]:
        raise ValueError("Previous 23-date exact original impact rank SHA mismatch")
    prior=list(csv.DictReader(io.StringIO(raw.decode("utf8"))))
    if len(prior)!=23 or len({r["source_observed_saturday"] for r in prior})!=23:
        raise ValueError("Previous 23 source-observed Saturdays not exact")
    if m["date_priority_order"]!=[x["source_observed_saturday"] for x in prior]:
        raise ValueError("Prior official-source priority order changed")
    x=prior[0]
    if not(x["source_observed_saturday"]==DAY and
           int(x["original_source_code_episode_rows"])==7 and
           int(x["impacted_unique_event_T_before_saturday_any_H"])==9 and
           int(x["original_event_T_ON_this_saturday"])==2):
        raise ValueError("Top historic source Saturday 2012-02-04 frozen impact changed")
    # Reverify every original source event T based on pinned derived original CSV
    ev=zipped["original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv"]
    if sha(ev)!=m["event_csv_sha256"] or len(ev)!=m["event_csv_bytes"]:
        raise ValueError("Private 2232-event derived original source bytes SHA mismatched")
    event_rows=list(csv.DictReader(io.StringIO(ev.decode("utf8"))))
    if len(event_rows)!=2232:
        raise ValueError("Original event date/issuer count changed")
    statuses={
        DAY:EVIDENCE_STATUS,
        "2012-03-03":"FSC_FIRST_PARTY_WORKDAY_LISTED_SECONDARY_REAL_TRADE_POSSIBLE_NOT_SOURCE_ADMITTED",
        "2012-12-22":"TWSE_FIRST_PARTY_MAKEUP_WORKDAY_2012_FSC_SECONDARY_ACTUAL_TRADE_RECORDED_NOT_ADMITTED",
        "2018-03-31":"TWSE_FIRST_PARTY_WORKDAY_CNA_REAL_TRADING_REPORTED_NOT_SHA_ADMITTED",
        "2018-12-22":"TWSE_FIRST_PARTY_WORKDAY_CNA_REAL_TRADING_REPORTED_NOT_SHA_ADMITTED",
        "2006-10-14":"THIRD_PARTY_REPRODUCTION_OF_REGULATOR_NOTICE_NOT_FIRST_PARTY",
    }
    priority=[]
    for rank,row in enumerate(prior,1):
        d=row["source_observed_saturday"]
        priority.append({
            "disputed_day":d,
            "source_priority_rank":rank,
            "original_prior_issuer_code_day_count":int(row["original_source_code_episode_rows"]),
            "impacted_prior_event_T_any_horizon":int(row["impacted_unique_event_T_before_saturday_any_H"]),
            "original_event_T_on_this_saturday":int(row["original_event_T_ON_this_saturday"]),
            "preregistered_primary_source_discovery_tier":statuses.get(d,"ONLY_PRIVATE_ISSUER_RAW_PLUS_COMMUNITY_XTAI_DATE_CONFLICT"),
            "TWSE_market_date_OPEN_admitted_under_original_SHA_proof":False,
            "TPEX_market_date_OPEN_admitted_under_independent_source_proof":False,
            "full_issuer_ordinary_PIT_order_fill_verified":False,
            "bulk_history_automatic_download_authorized":False,
        })
    dst=io.StringIO(newline="")
    w=csv.DictWriter(dst,fieldnames=FIELDS,extrasaction="raise",lineterminator="\n")
    w.writeheader();w.writerows(priority)
    table=dst.getvalue().encode("utf8")
    manifest={
        "schema":SCHEMA,"priority_day":DAY,
        "original_2232_event_23_saturday_source_sha256":STUDY_ZIP_SHA,
        "original_2232_events_untouched":2232,
        "distinct_original_source_saturdays":23,
        "prior_2012_feb04_candidate_horizons_sensitive_event_Ts":9,
        "prior_2012_feb04_source_saturday_T_anchors":2,
        "primary_FSC_SFB_february2012_original_bulletin_URL":FSC_DOC,
        "primary_original_FSC_feb2012_Securities_Market_Makeup_Workday_date":DAY,
        "FSC_source_original_pdf_byte_sha256_archived":False,
        "secondary_2012_dec22_contemporaneous_market_recap_reports_real_Feb04_turnover_1468_yi_twd":True,
        "secondary_trading_source_URL":SECONDARY_TRADING_2012,
        "secondary_2012_jan09_reports_TWSE_preannounced_Saturday_trading_URL":SECONDARY_PREANNOUNCEMENT_2012,
        "TWSE_2012_12_month_source_example_only_URL":OTHER_OFFICIAL_INDEX_EXAMPLE,
        "TWSE_general_site_terms_URL":TWSE_TERMS,
        "TPEX_general_site_terms_URL":TPEX_TERMS,
        "source_licensed_OGD11755_current_default_has_only_9_Nov2026_dates":True,
        "historical_parameterized_date_auto_query_had_separate_rights_permission_verified":False,
        "NO_unpermitted_bulk_download_or_market_HTTP":True,
        "2012_02_04_TWSE_FIRST_PARTY_ORIGINAL_SETTLED_MARKET_TRADING_SHA_ADMITTED":False,
        "2012_02_04_TPEX_independent_open_evidence_verified":False,
        "all_23_historical_market_sessions_still_NOT_VERIFIED":True,
        "no_issuer_day_fillability_or_price_assumed":True,
        "no_original_event_pattern_control_or_return_edited":True,
        "prior_23_date_source_priority_sha256":sha(table),
        "prior_23_date_source_priority_bytes":len(table),
    }
    return {
        "23_historical_saturdays_primary_evidence_triage_PRIVATE.csv":table,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED",
            "original_2012_feb04_first_party_workday_plus_reported_market_trade_evidence":"DISCOVERY_TIER_ONLY",
            "FSC_PDF_SHA_not_yet_independently_archived":True,
            "TWSE_issuer_market_Saturday_OFFICIAL_OPEN_ADMITTED":False,
            "TPEX_market_Saturday_OFFICIAL_OPEN_ADMITTED":False,
            "missing_days_not_closed_and_no_future_T_leak":True,
            "no_2012_monthly_historical_site_bulk_automation":True,
            "no_2006_2025_fullmarket_PIT_adjusted_afterfee_OOS_profit":True,
        }),
    }

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--previous-2232-saturday-impact-zip",required=True,type=Path)
    ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    result=evidence_register(args.previous_2232_saturday_impact_zip.read_bytes())
    if args.verify:
        for name,b in result.items():
            f=args.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=b:
                raise ValueError("Independent original source triage output bytes different: "+name)
    else:
        args.out.mkdir(parents=True,exist_ok=False)
        for name,b in result.items():
            (args.out/name).write_bytes(b)
    print(json.dumps({"status":"STOP_REVIEW_REQUIRED",
        "source_event_prior_count":2232,
        "date":DAY,"affected_before_event_T_count":9,
        "Saturday_event_T_anchor_count":2,
        "source_tier":EVIDENCE_STATUS,
        "TWSE_session_admitted":False,"TPEX_session_admitted":False,
        "original_source_verified":args.verify},ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()
