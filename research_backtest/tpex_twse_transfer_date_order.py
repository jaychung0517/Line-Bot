"""Offline two licensed archival sources: TPEx applications vs TWSE transfer notes.

A matching code and plausible date sequence are NOT verified company identity,
listing transfer, first tradable day, publication PIT or strategy return.
"""
import argparse,csv,hashlib,io,json
from collections import defaultdict,Counter
from pathlib import Path
from research_backtest.tpex_ogd11394_applications import parse
from research_backtest.tpex_ogd11394_gate import evaluate

TPEX_SHA="fd3b669a8277b9f1d73b0a762d3900a8af4d4c82e70684fb987939aa68551b32"
TWSE_SHA="7a6142157953fecd71bba1cd5f245a7867e53095d99e2aa50d0997ac2b872080"
TWSE_LIST_SHA="59c11d71af978446cdf987be80910d6ec126594944342e3d81189f11a5c23844"
TWSE_EXIT_SHA="3ba1395a7549d8ebee35c02350bb5470c9cdde68ddc4339a461b6d19953a9228"
COLUMNS=("code","twse_reported_date","tpex_application_event_count",
         "tpex_reported_dates_json","comparison","verified_issuer_identity",
         "verified_transfer_date","verified_pit_membership")
BLOCK=("historical_issuer_universe_verified","true_transfer_events_verified",
       "complete_daily_ohlcv_verified","full_market_backtest_enabled")

def sha(b):return hashlib.sha256(b).hexdigest()

def csvdata(rows):
    s=io.StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=COLUMNS,lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return s.getvalue().encode("utf-8")

def compare(tp,tw,*,tpex_sha=TPEX_SHA,twse_sha=TWSE_SHA,n_tp=825,n_tw=241):
    for d in (tp,tw):
        if d.is_symlink() or not d.is_dir():raise ValueError("Missing/unsafe original source artifact")
    tm=json.loads((tp/"manifest.json").read_text())
    wm=json.loads((tw/"manifest.json").read_text())
    wq=json.loads((tw/"quality_gate.json").read_text())
    tq=evaluate(tm,tp)
    if tq["status"]!="STOP_REVIEW_REQUIRED" or tq["errors"]:
        raise ValueError("Original TPEx source gate not verified")
    if (wm.get("state")!="TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY"
        or wm.get("source_raw_sha256")!={"twse_11542":TWSE_LIST_SHA,"twse_11543":TWSE_EXIT_SHA}
        or wm.get("total_otc_transfer_note_leads")!=n_tw
        or wm.get("full_market_backtest_enabled") is not False
        or wq.get("status")!="STOP_REVIEW_REQUIRED" or wq.get("errors")!=[]):
        raise ValueError("TWSE original-source gate/archive identity changed")
    p=tp/"original.csv";q=tw/"otc_transfer_note_candidates.csv"
    if p.is_symlink() or q.is_symlink():raise ValueError("Symlinked raw evidence")
    a,b=p.read_bytes(),q.read_bytes()
    if sha(a)!=tpex_sha or sha(a)!=tm.get("original_sha256"):
        raise ValueError("TPEx original SHA256 mismatched")
    if sha(b)!=twse_sha or sha(b)!=wm.get("otc_transfer_note_candidates.csv_sha256"):
        raise ValueError("TWSE original derived CSV SHA256 mismatched")
    if len(a)!=tm.get("original_bytes") or len(b)!=wm.get("otc_transfer_note_candidates.csv_bytes"):
        raise ValueError("Source byte length mismatched")
    source=parse(a); apps=source.pop("rows")
    if len(apps)!=n_tp:raise ValueError("Unexpected original TPEx application count")
    by=defaultdict(list)
    for r in apps:by[r["security_code"]].append(r)
    twrows=list(csv.DictReader(io.StringIO(b.decode("utf-8-sig"),newline="")))
    if len(twrows)!=n_tw or len({r["code"] for r in twrows})!=n_tw:
        raise ValueError("TWSE transfer note list changed")
    output=[]
    for r in sorted(twrows,key=lambda x:x["code"]):
        if r["otc_to_twse_marked"]!="True" or r["issuer_identity_verified"]!="False":
            raise ValueError("Unverified TWSE source claims changed")
        same=by.get(r["code"],[])
        dates=sorted({x["source_reported_first_otc_trade_date"] for x in same
                      if x["source_reported_first_otc_trade_date"]})
        start=r["reported_listing_date"]
        if not same:status="NO_APPLICATION_MATCH_UNKNOWN"
        elif not start:status="TWSE_START_UNKNOWN"
        elif not dates:status="TPEX_START_UNKNOWN"
        elif max(dates)<=start:status="DATES_CONSISTENT_TPEX_BEFORE_TWSE"
        elif min(dates)>start:status="DATE_ORDER_CONFLICT"
        else:status="MULTIPLE_APPLICATION_DATES_STRADDLE"
        output.append(dict(code=r["code"],twse_reported_date=start,
                           tpex_application_event_count=len(same),
                           tpex_reported_dates_json=json.dumps(dates),
                           comparison=status,verified_issuer_identity=False,
                           verified_transfer_date=False,verified_pit_membership=False))
    c=Counter(x["comparison"] for x in output)
    matched=[x for x in output if x["tpex_application_event_count"]]
    summary=dict(schema_version=1,state="TWO_ARCHIVED_LICENSED_SOURCES_CANDIDATE_ONLY",
                 source_runs={"tpex":43155784184,"twse":43151992363},
                 tpex_original_sha256=sha(a),twse_transfer_csv_sha256=sha(b),
                 tpex_application_rows=len(apps),twse_transfer_note_rows=len(output),
                 matching_codes=len(matched),
                 matching_application_events=sum(x["tpex_application_event_count"] for x in matched),
                 multi_application_matching_codes=sum(x["tpex_application_event_count"]>1 for x in matched),
                 status_counts=dict(sorted(c.items())),
                 verified_transfer_events=0,real_coverage_pct=None,
                 **{k:False for k in BLOCK})
    return summary,output

def run(tp,tw,out,**kw):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,rows=compare(tp,tw,**kw)
        b=csvdata(rows)
        (out/"candidate_transfer_date_order.csv").write_bytes(b)
        m.update(output_sha256=sha(b),output_bytes=len(b))
    except (ValueError,OSError,TypeError,KeyError,IndexError,UnicodeError) as e:
        m=dict(schema_version=1,state="STOP_ERROR",error=str(e)[:200],
               **{k:False for k in BLOCK})
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return m

def verify(tp,tw,out,**kw):
    errors=[]
    try:
        m=json.loads((out/"manifest.json").read_text())
        expected,rows=compare(tp,tw,**kw)
        if m.get("state")!=expected["state"]:errors.append("Unapproved audit state")
        for k in BLOCK:
            if m.get(k) is not False:errors.append("Unverified backtest source flag: "+k)
        for k,v in expected.items():
            if m.get(k)!=v:errors.append("Original source replay mismatch: "+k)
        path=out/"candidate_transfer_date_order.csv"
        if path.is_symlink() or not path.is_file():
            errors.append("Derived CSV missing/unsafe")
        else:
            raw=path.read_bytes()
            if raw!=csvdata(rows) or sha(raw)!=m.get("output_sha256") or len(raw)!=m.get("output_bytes"):
                errors.append("Derived candidate CSV modified")
    except (ValueError,OSError,TypeError,KeyError,IndexError,UnicodeError):
        errors.append("Original source replay failed")
    v=dict(status="STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
           exit_code=2 if errors else 3,errors=errors,
           pending=["Code match or chronological date order never proves same issuer or actual transfer",
                    "Unmatched application is unknown history, not proof company was never OTC listed",
                    "Need legal registration IDs, official TPEx exit and TWSE transfer effective day",
                    "Need historical ordinary-stock class, trading sessions, corporate actions and PIT",
                    "No full 2006-2025 daily price/backtest profitability conclusion"],
           historical_issuer_universe_verified=False,
           full_market_backtest_enabled=False,next_stage_started=False)
    (out/"quality_gate.json").write_text(json.dumps(v,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return v

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--tpex",type=Path,required=True)
    p.add_argument("--twse",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("two-source-transfer-diagnostics"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        r=verify(a.tpex,a.twse,a.out);print(json.dumps(r,ensure_ascii=False))
        raise SystemExit(r["exit_code"])
    m=run(a.tpex,a.twse,a.out)
    print(json.dumps({k:m.get(k) for k in (
        "state","matching_codes","matching_application_events",
        "multi_application_matching_codes","status_counts","error")},ensure_ascii=False))

if __name__=="__main__":main()
