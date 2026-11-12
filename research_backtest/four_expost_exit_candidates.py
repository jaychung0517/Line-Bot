"""Offline check four missing-from-current TWSE codes against prior TWSE exits.

A code and ex-post dated termination are NOT proof of legally identical
issuer history, security type, PIT publication, or ordinary-share fills.
"""
from __future__ import annotations
import argparse,csv,hashlib,io,json
from pathlib import Path
from research_backtest.twse_delisted_probe import parse_html,URL
from research_backtest.twse_delisted_gate import evaluate as source_gate

PREV_RUN=43158899402
DELIST_RUN=43011367739
PREV_HASH="c112a87cfe330091c4fe0a0630d4b53a963de47262905b039909da89f7a53ace"
EXIT_HASH="3ba1395a7549d8ebee35c02350bb5470c9cdde68ddc4339a461b6d19953a9228"
EXPECTED_ABSENT=("2479","3080","3454","4733")
COLS=("code","current_twse_snapshot_found","expost_twse_termination_name",
      "expost_twse_termination_date","event_relative_to_2006_2025",
      "company_registration_identity_on_termination_verified",
      "past_common_stock_verified","trading_eligibility_verified","pit_verified")
BLOCK=("full_market_backtest_enabled","historic_issuer_identity_verified",
       "company_episode_verified","ordinary_stock_verified","event_pit_verified")

def digest(b):return hashlib.sha256(b).hexdigest()

def reconcile(prior_rows,exit_rows):
    if len(prior_rows)!=49 or len({r["code"] for r in prior_rows})!=49:
        raise ValueError("Previous source must contain 49 unique candidate codes")
    missing=sorted(r["code"] for r in prior_rows if r["current_twse_code_found"]=="False")
    if missing!=list(EXPECTED_ABSENT):
        raise ValueError("Expected exactly four unchanged absence candidates")
    dates={}
    for entry in exit_rows:
        code=entry["stock_id"]
        dates.setdefault(code,[]).append(entry)
    out=[]
    for code in missing:
        matches=dates.get(code,[])
        if len(matches)!=1:
            raise ValueError("Termination source absent or multiple events require review: "+code)
        row=matches[0]
        if row["security_type_verified"] is not False or row["known_at_event_time"] is not False:
            raise ValueError("Prior official termination incorrectly treated as PIT or ordinary stock")
        day=row["delisted_date"]
        relative=("WITHIN_2006_2025" if "2006-01-01"<=day<="2025-12-31"
                  else "AFTER_2025" if day>"2025-12-31" else "BEFORE_2006")
        out.append({
          "code":code,"current_twse_snapshot_found":False,
          "expost_twse_termination_name":row["company_name"],
          "expost_twse_termination_date":day,
          "event_relative_to_2006_2025":relative,
          "company_registration_identity_on_termination_verified":False,
          "past_common_stock_verified":False,
          "trading_eligibility_verified":False,"pit_verified":False
        })
    return out

def encode(rows):
    f=io.StringIO(newline="");writer=csv.DictWriter(f,fieldnames=COLS,lineterminator="\n")
    writer.writeheader();writer.writerows(rows)
    return f.getvalue().encode("utf-8")

def replay(current,terminations,*,current_hash=PREV_HASH,exit_hash=EXIT_HASH):
    for folder in (current,terminations):
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Missing/unsafe source archive")
    cm=json.loads((current/"manifest.json").read_text(encoding="utf-8"))
    cq=json.loads((current/"quality_gate.json").read_text(encoding="utf-8"))
    em=json.loads((terminations/"manifest.json").read_text(encoding="utf-8"))
    eq=source_gate(em,terminations)
    if (cm.get("state")!="CURRENT_ID_ONLY_NO_HISTORICAL_VERIFICATION" or
        cm.get("statistics",{}).get("cross_source_matched_application_codes")!=49 or
        cm.get("statistics",{}).get("matched_not_in_current_twse")!=list(EXPECTED_ABSENT) or
        cm.get("full_market_backtest_enabled") is not False or
        cq.get("status")!="STOP_REVIEW_REQUIRED" or cq.get("errors")!=[]):
        raise ValueError("Prior current-ID overlay original gate failed")
    if (em.get("state")!="observed" or em.get("source_url")!=URL or
        em.get("observations")!=265 or eq.get("status")!="STOP_REVIEW_REQUIRED" or eq.get("errors")):
        raise ValueError("Original TWSE historical termination gate failed")
    p=current/"49_current_registration_leads.csv"
    q=terminations/"raw_twse_delist.html"
    if p.is_symlink() or q.is_symlink() or not p.is_file() or not q.is_file():
        raise ValueError("Unsafe source files")
    a,b=p.read_bytes(),q.read_bytes()
    if (digest(a)!=current_hash or digest(a)!=cm.get("derived_sha256") or
        len(a)!=cm.get("derived_bytes")):
        raise ValueError("Pinned prior 49-case SHA256 mismatch")
    if (digest(b)!=exit_hash or digest(b)!=em.get("raw_sha256") or
        len(b)!=em.get("raw_bytes")):
        raise ValueError("Pinned original TWSE terminated-listing SHA256 mismatch")
    older=list(csv.DictReader(io.StringIO(a.decode("utf-8"),newline="")))
    terminated=parse_html(b)
    result=reconcile(older,terminated)
    counts={"source_49_rows":len(older),"source_265_term_records":len(terminated),
            "current_snapshot_absent_with_expost_termination_record":len(result),
            "termination_within_2006_2025":sum(r["event_relative_to_2006_2025"]=="WITHIN_2006_2025" for r in result),
            "termination_after_2025":sum(r["event_relative_to_2006_2025"]=="AFTER_2025" for r in result),
            "fully_issuer_verified":0}
    m={"schema_version":1,"state":"FOUR_EXPOST_TERMINATION_CODE_LEADS_ONLY",
       "source_runs":{"current_49":PREV_RUN,"twse_terminations":DELIST_RUN},
       "source_sha256":{"prior_current_49_csv":digest(a),"twse_termination_original_html":digest(b)},
       "summary":counts,"whole_market_coverage_pct":None,**{k:False for k in BLOCK}}
    return m,result

def run(current,terminations,out,**pins):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,rows=replay(current,terminations,**pins)
        data=encode(rows)
        (out/"four_expost_twse_exit_leads.csv").write_bytes(data)
        m["derived_sha256"],m["derived_bytes"]=digest(data),len(data)
    except (ValueError,OSError,KeyError,TypeError,IndexError,UnicodeError) as e:
        m={"schema_version":1,"state":"STOP_ERROR","reason":str(e)[:230],
           **{k:False for k in BLOCK}}
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return m

def verify(current,terminations,out,**pins):
    errors=[]
    try:
        m=json.loads((out/"manifest.json").read_text())
        expected,rows=replay(current,terminations,**pins)
        if m.get("state")!=expected["state"]:errors.append("Unexpected official evidence state")
        for k in BLOCK:
            if m.get(k) is not False:errors.append("Unsupported issuer/PIT/backtest claim "+k)
        for k,v in expected.items():
            if m.get(k)!=v:errors.append("Replay manifest mismatch: "+k)
        f=out/"four_expost_twse_exit_leads.csv"
        if f.is_symlink() or not f.is_file():errors.append("Derived evidence missing or symlinked")
        else:
            b=f.read_bytes()
            if b!=encode(rows) or digest(b)!=m.get("derived_sha256") or len(b)!=m.get("derived_bytes"):
                errors.append("Four-row derived CSV not exactly reproducible")
    except (ValueError,OSError,KeyError,TypeError,IndexError,UnicodeError):
        errors.append("Unable to independently replay official historical termination source")
    q={"status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
       "exit_code":2 if errors else 3,"errors":errors,
       "pending":["Termination source ex-post code match does NOT certify same legal issuer, ordinary shares, or whole historic listing interval",
                  "2026 termination of 3454 must NEVER remove its potential 2006-2025 market history due to survivorship bias",
                  "2007/2013/2016 termination leads require exact final trading day and any later reentry verified independently",
                  "Still missing official TPEx exit history, full daily OHLCV, market sessions, actions and PIT",
                  "No verified investable returns or strategy effectiveness conclusion"],
       "full_market_backtest_enabled":False,"next_stage_started":False}
    (out/"quality_gate.json").write_text(json.dumps(q,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return q

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--current",type=Path,required=True)
    p.add_argument("--terminated",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("expost-exit-evidence"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        q=verify(a.current,a.terminated,a.out)
        print(json.dumps(q,ensure_ascii=False));raise SystemExit(q["exit_code"])
    m=run(a.current,a.terminated,a.out)
    print(json.dumps({"state":m.get("state"),"summary":m.get("summary"),"reason":m.get("reason")},ensure_ascii=False))

if __name__=="__main__":main()
