"""Private retrospective 7-pattern matched-control adequacy x Saturday date-risk audit.

Join exactly two SHA-pinned previous user-owned NONCOMMERCIAL private research
archives, with ZERO market HTTP, no new stock search and no recalculation of
prices/returns. The source is 16 retrospective EXIT codes, not the full PIT
investable TWSE+TPEx market. Pattern matches overlap. A return comparison may
be numerically available but statistically uninformative with n=0/1/3/5.
Calendar source Saturday flags are EXPOST audit tags, NEVER T-close features.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

PAIR_SHA="c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24"
CAL_SHA="c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
PAIR_ARTIFACT=13942492513
CAL_ARTIFACT=13993494627
PAIR_EVENT_FILE="event_tminus1_patterns.csv"
PAIR_CONTROL_FILE="matched_nonspike_control_pairs.csv"
CAL_EVENT_FILE="original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv"
SCHEMA="RETROSPECTIVE_16_EXIT_CODE_7_PATTERN_MATCH_ADEQUACY_CALENDAR_RISK_V1"
PATTERNS=("low_base","spring_reclaim","bullish_fvg","prior_20d_breakout",
          "prior_52w_breakout","breakout_momentum","support_resistance_flip")
GROUPS=("ALL_EVENTS",)+PATTERNS
STATUSES=("MATCHED","NO_VALID_CONTROL","SOURCE_QA_EXCLUDED","FORWARD_CENSORED_OR_INVALID")
SUMMARY_FIELDS=("group","original_signals","source_calendar_candidate_date_risk",
                "event_T_anchor_missing_from_XTAI","Tplus1_candidate_shift",
                "Tplus3_candidate_shift","Tplus5_candidate_shift",
                "matched_nonspike_pairs","matched_calendar_candidate_risk",
                "matched_without_calendar_candidate_risk",
                "no_valid_nonspike_control","source_QA_excluded",
                "forward_source_censored_or_invalid","matched_comparability_status",
                "issuer_PIT_venue_and_real_execution_verified")
EVENT_FIELDS=("stock_id","event_day","original_7_Tminus1_pattern_flags",
              "candidate_T_anchor_missing","candidate_Tplus1_shift",
              "candidate_Tplus3_shift","candidate_Tplus5_shift",
              "any_calendar_candidate_risk","ALL_EVENTS_match_status",
              "matched_by_pattern_group","market_calendar_and_issuer_PIT_verified",
              "no_returns_or_real_fills_exported")
EXPECTED={
 "ALL_EVENTS":(2232,72,538,16),
 "low_base":(215,6,60,1),
 "spring_reclaim":(34,0,3,0),
 "bullish_fvg":(375,13,28,0),
 "prior_20d_breakout":(207,7,1,0),
 "prior_52w_breakout":(41,0,0,0),
 "breakout_momentum":(221,5,5,0),
 "support_resistance_flip":(46,1,1,0),
}
EXPECTED_PAIR_STATUS={
 "MATCHED":636,"NO_VALID_CONTROL":2261,
 "SOURCE_QA_EXCLUDED":444,"FORWARD_CENSORED_OR_INVALID":30,
}

def sha(data:bytes)->str:
    return hashlib.sha256(data).hexdigest()

def canonical(obj)->bytes:
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,
                       separators=(",",":"))+"\n").encode("utf8")

def archive(data:bytes,expected:str)->dict[str,bytes]:
    if sha(data)!=expected:
        raise ValueError("Original immutable private research source archive SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.testzip() is not None or len(z.namelist())!=len(set(z.namelist())):
            raise ValueError("Original source archive CRC or duplicate member failure")
        return {name:z.read(name) for name in z.namelist()}

def checked_member(z:dict,filename:str,manifest:dict,prefix:str)->bytes:
    data=z.get(filename)
    if data is None or sha(data)!=manifest[prefix+"_sha256"] or len(data)!=manifest[prefix+"_bytes"]:
        raise ValueError("Original prior source member SHA/count drift: "+filename)
    return data

def rows(raw:bytes)->list[dict[str,str]]:
    table=list(csv.DictReader(io.StringIO(raw.decode("utf8"))))
    if not table or not all(isinstance(x,dict) and None not in x for x in table):
        raise ValueError("Missing or malformed original source CSV")
    return table

def bit(row:dict,key:str)->bool:
    if row.get(key) not in ("True","False"):
        raise ValueError("Source tri-state or missing binary field: "+key)
    return row[key]=="True"

def group_report(original_events:list[dict],pairs:list[dict],cal:list[dict],
                 *,enforce_real_source_counts:bool=False)->tuple[list[dict],list[dict],dict]:
    evmap={}
    for e in original_events:
        key=(e["stock_id"],e["event_day"])
        if key in evmap:raise ValueError("Duplicate original T source signal")
        for name in PATTERNS:bit(e,name)
        evmap[key]=e
    calm={}
    for c in cal:
        key=(c["stock_id"],c["original_frozen_event_T"])
        if key in calm:raise ValueError("Duplicate Saturday candidate T source signal")
        for field in ("T_on_original_source_observed_non_XTAI_saturday",
                      "any_candidate_horizon_date_changes",
                      "candidate_Tplus1_date_changes","candidate_Tplus3_date_changes",
                      "candidate_Tplus5_date_changes"):
            bit(c,field)
        calm[key]=c
    if set(evmap)!=set(calm):
        raise ValueError("Prior original matched and calendar event T universes differ")
    pairmap={}
    states=Counter()
    for p in pairs:
        group=p["group"]
        key=(p["stock_id"],p["event_day"])
        if group not in GROUPS or key not in evmap or (group,key) in pairmap:
            raise ValueError("Unknown group, missing original event, or repeated matched pair")
        if group!="ALL_EVENTS" and not bit(evmap[key],group):
            raise ValueError("A pattern pair claims a signal without that frozen pattern")
        if p["match_status"] not in STATUSES:
            raise ValueError("Unknown matched-control source QA state")
        if (p["match_status"]=="MATCHED" and not p.get("control_day")):
            raise ValueError("Matched pair lacks dated same-source control")
        states[p["match_status"]]+=1
        pairmap[(group,key)]=p
    for key,e in evmap.items():
        expected={"ALL_EVENTS"}|{g for g in PATTERNS if bit(e,g)}
        actual={g for g in GROUPS if (g,key) in pairmap}
        if actual!=expected:
            raise ValueError("Original pattern labels and pair group membership disagree")
    group_rows=[]
    for group in GROUPS:
        keys=[key for key,e in evmap.items() if group=="ALL_EVENTS" or bit(e,group)]
        affected=[k for k in keys if
            bit(calm[k],"T_on_original_source_observed_non_XTAI_saturday")
            or bit(calm[k],"any_candidate_horizon_date_changes")]
        matched=[k for k in keys if pairmap[(group,k)]["match_status"]=="MATCHED"]
        matched_risk=[k for k in matched if k in affected]
        states_here=Counter(pairmap[(group,k)]["match_status"] for k in keys)
        if sum(states_here.values())!=len(keys):
            raise ValueError("Matched source group denominators disagree")
        row={
            "group":group,"original_signals":len(keys),
            "source_calendar_candidate_date_risk":len(affected),
            "event_T_anchor_missing_from_XTAI":sum(bit(calm[k],"T_on_original_source_observed_non_XTAI_saturday") for k in keys),
            **{f"Tplus{h}_candidate_shift":sum(bit(calm[k],f"candidate_Tplus{h}_date_changes") for k in keys)
               for h in (1,3,5)},
            "matched_nonspike_pairs":len(matched),
            "matched_calendar_candidate_risk":len(matched_risk),
            "matched_without_calendar_candidate_risk":len(matched)-len(matched_risk),
            "no_valid_nonspike_control":states_here["NO_VALID_CONTROL"],
            "source_QA_excluded":states_here["SOURCE_QA_EXCLUDED"],
            "forward_source_censored_or_invalid":states_here["FORWARD_CENSORED_OR_INVALID"],
            "matched_comparability_status":(
                "NO_MATCHED_CONTROL_CANNOT_TEST_PATTERN" if not matched else
                "EXTREMELY_SPARSE_N_UNDER_10" if len(matched)<10 else
                "SPARSE_N_UNDER_30" if len(matched)<30 else
                "EXPLORATORY_RETROSPECTIVE_NOT_OOS_PIT"),
            "issuer_PIT_venue_and_real_execution_verified":False,
        }
        if enforce_real_source_counts and (
            len(keys),len(affected),len(matched),len(matched_risk))!=EXPECTED[group]:
            raise ValueError("Frozen original group/matched/calendar-risk counts changed: "+group)
        group_rows.append(row)
    if enforce_real_source_counts and (
        len(evmap)!=2232 or len(pairs)!=3371 or dict(states)!=EXPECTED_PAIR_STATUS):
        raise ValueError("Original 16-code matched population/status denominator changed")
    event_rows=[]
    for key in sorted(evmap):
        e,c=evmap[key],calm[key]
        anchor=bit(c,"T_on_original_source_observed_non_XTAI_saturday")
        anyrisk=anchor or bit(c,"any_candidate_horizon_date_changes")
        event_rows.append({
            "stock_id":key[0],"event_day":key[1],
            "original_7_Tminus1_pattern_flags":"|".join(g for g in PATTERNS if bit(e,g)),
            "candidate_T_anchor_missing":anchor,
            **{f"candidate_Tplus{h}_shift":bit(c,f"candidate_Tplus{h}_date_changes") for h in (1,3,5)},
            "any_calendar_candidate_risk":anyrisk,
            "ALL_EVENTS_match_status":pairmap[("ALL_EVENTS",key)]["match_status"],
            "matched_by_pattern_group":"|".join(g for g in PATTERNS
                if (g,key) in pairmap and pairmap[(g,key)]["match_status"]=="MATCHED"),
            "market_calendar_and_issuer_PIT_verified":False,
            "no_returns_or_real_fills_exported":True,
        })
    return group_rows,event_rows,dict(sorted(states.items()))

def csv_bytes(columns,values):
    out=io.StringIO(newline="")
    writer=csv.DictWriter(out,fieldnames=columns,lineterminator="\n",extrasaction="raise")
    writer.writeheader();writer.writerows(values)
    return out.getvalue().encode("utf8")

def compute(pairs_zip:bytes,saturday_zip:bytes)->dict[str,bytes]:
    original=archive(pairs_zip,PAIR_SHA)
    historic=archive(saturday_zip,CAL_SHA)
    a=json.loads(original["manifest.json"])
    b=json.loads(historic["manifest.json"])
    if (a.get("state")!="FROZEN_16_HISTORIC_CODES_SEVEN_TMINUS1_PATTERNS_MATCHED_CONTROLS_EXPLORATORY"
        or a.get("source_zip_sha256")!="5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
        or a.get("ordinary_share_and_issuer_pit_verified") is not False
        or b.get("schema")!="UNOFFICIAL_XTAI_23_SATURDAY_2232_SOURCE_SIGNAL_HORIZON_SENSITIVITY_ONLY"
        or b.get("count_summary",{}).get("original_2232_event_Ts")!=2232
        or b.get("count_summary",{}).get("total_distinct_original_events_with_shift_or_weekend_anchor")!=72):
        raise ValueError("Prior source PIT/issuer/calendar licensing or original denominator gate changed")
    ev=rows(checked_member(original,PAIR_EVENT_FILE,a,"event_ledger"))
    pairs=rows(checked_member(original,PAIR_CONTROL_FILE,a,"pair_ledger"))
    cal=rows(checked_member(historic,CAL_EVENT_FILE,b,"event_csv"))
    groups,linked,statuses=group_report(ev,pairs,cal,enforce_real_source_counts=True)
    group_data=csv_bytes(SUMMARY_FIELDS,groups)
    event_data=csv_bytes(EVENT_FIELDS,linked)
    manifest={
        "schema":SCHEMA,
        "source_private_16_code_original_pairs_zip_sha256":PAIR_SHA,
        "source_private_original_2232_calendar_risk_zip_sha256":CAL_SHA,
        "pattern_label_asof_original_T_minus_1_only":True,
        "overlapping_seven_pattern_event_cohorts_not_additive":True,
        "entire_original_source_event_population":2232,
        "original_controls_by_group_status_count":statuses,
        "original_ALL_EVENTS_valid_matched_nonspike_controls":538,
        "original_16_code_events_with_source_calendar_candidate_risk":72,
        "calendar_instrument_and_status_source_is_NOT_authoritative_TWSE_TPEX":True,
        "matched_controls_may_have_own_unverified_calendar_risk_not_measured":True,
        "expost_calendar_flags_NOT_used_to_reselect_events_or_controls":True,
        "no_new_market_or_provider_HTTP":True,
        "no_source_gross_or_net_returns_and_no_trade_fills_reexported":True,
        "original_provider_FinMind_Free_PRIVATE_NONCOMMERCIAL":True,
        "not_complete_2006_2025_TWSE_TPEX_PIT_ordinary_share_backtest":True,
        "group_counts":[{k:v for k,v in g.items() if k not in (
            "issuer_PIT_venue_and_real_execution_verified",)}
            for g in groups],
        "group_csv_sha256":sha(group_data),"group_csv_bytes":len(group_data),
        "event_csv_sha256":sha(event_data),"event_csv_bytes":len(event_data),
    }
    return {
        "seven_patterns_frozen_matched_control_coverage_and_calendar_risk.csv":group_data,
        "private_2232_original_events_pattern_match_and_calendar_risk.csv":event_data,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED",
            "matched_control_N_under_10_patterns_cannot_support_effectiveness":True,
            "original_16_exit_code_selection_is_retrospective_nonrepresentative":True,
            "source_calendar_candidate_error_and_control_PIT_unverified":True,
            "no_original_reselection_or_aftercost_OOS_net_PnL":True,
        }),
    }

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--original-16-matched-pairs-zip",type=Path,required=True)
    parser.add_argument("--original-2232-calendar-risk-zip",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--verify",action="store_true")
    x=parser.parse_args()
    outputs=compute(x.original_16_matched_pairs_zip.read_bytes(),
                    x.original_2232_calendar_risk_zip.read_bytes())
    if x.verify:
        for name,data in outputs.items():
            f=x.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=data:
                raise ValueError("Independent pinned matched + calendar cohort join output bytes drift: "+name)
    else:
        x.out.mkdir(parents=True,exist_ok=False)
        for name,data in outputs.items(): (x.out/name).write_bytes(data)
    m=json.loads(outputs["manifest.json"])
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED","event_count":2232,
        "valid_ALL_EVENTS_matched_controls":538,
        "calendar_candidate_risk_unique_events":72,
        "group_counts":[{"group":g["group"],"n":g["original_signals"],
                         "matched":g["matched_nonspike_pairs"],
                         "calendar_exposed":g["source_calendar_candidate_date_risk"]}
                         for g in m["group_counts"]],
        "verified":x.verify,
    },ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()
