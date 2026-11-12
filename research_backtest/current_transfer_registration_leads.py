"""Offline registration-ID overlay: source leads, NOT historic issuer proof."""
import argparse,csv,hashlib,io,json
from pathlib import Path
from research_backtest.dual_market_current_identity import load_snapshot

PRIOR_HASH="7fc12aeac25d682a7018a2b1f3153ca3ed0a2d05c8dcf8cfc76f77921d07ff75"
TW_RAW="26c46733351561987c3e5c535d2d731f168572231637c10034255ad276bcedf4"
TW_NORM="34d21e97bd2839bd74383b0d4b0e27401e7fc95a041d487e455c4d0ce0416fdb"
OTC_RAW="40ab786568f05311928d1fabdad2a0f72cd99934a719816f9830783cddbc195f"
OTC_NORM="2522a767b97d759179d95479765bee00cc82472fec518969cff5ba6452a7357f"
KEYS=("full_market_backtest_enabled","historical_issuer_day_verified",
      "same_historical_issuer_verified","historical_transfer_verified",
      "historical_pit_verified")
HEAD=("code","prior_date_class","historical_tpex_application_events",
      "current_twse_code_found","current_twse_registration_id",
      "current_twse_company_name","current_tpex_code_found",
      "historical_tpex_registration_id_verified","same_historical_issuer_verified",
      "official_transfer_date_verified","pit_snapshot_name_verified")

def digest(b):return hashlib.sha256(b).hexdigest()

def make_rows(prior,twse,tpex):
    if len(prior)!=241 or len({r["code"] for r in prior})!=241:
        raise ValueError("Expected 241 distinct prior source-note codes")
    output=[]
    for r in sorted(prior,key=lambda x:x["code"]):
        if any(r[k]!="False" for k in
               ("verified_issuer_identity","verified_transfer_date","verified_pit_membership")):
            raise ValueError("Prior source illegally promoted issuer verification")
        code=r["code"]
        t=twse.get(code)
        p=tpex.get(code)
        output.append({
          "code":code,"prior_date_class":r["comparison"],
          "historical_tpex_application_events":int(r["tpex_application_event_count"]),
          "current_twse_code_found":bool(t),
          "current_twse_registration_id":t["company_registration_id"] if t else "",
          "current_twse_company_name":t["company_name"] if t else "",
          "current_tpex_code_found":bool(p),
          "historical_tpex_registration_id_verified":False,
          "same_historical_issuer_verified":False,
          "official_transfer_date_verified":False,
          "pit_snapshot_name_verified":False,
        })
    matched=[x for x in output if x["historical_tpex_application_events"]>0]
    return matched,{
      "all_prior_transfer_note_codes":len(output),
      "cross_source_matched_application_codes":len(matched),
      "matched_current_twse_count":sum(bool(r["current_twse_code_found"]) for r in matched),
      "matched_current_twse_usable_registration_ids":sum(bool(r["current_twse_registration_id"]) for r in matched),
      "matched_not_in_current_twse":sorted(r["code"] for r in matched if not r["current_twse_code_found"]),
      "matched_current_tpex_count":sum(bool(r["current_tpex_code_found"]) for r in matched),
      "date_order_compatible_with_current_twse_id":sum(
        bool(r["current_twse_registration_id"]) and
        r["prior_date_class"]=="DATES_CONSISTENT_TPEX_BEFORE_TWSE" for r in matched),
      "all_transfer_notes_current_twse_count":sum(bool(r["current_twse_code_found"]) for r in output),
      "confirmed_historical_transfers":0
    }

def csv_bytes(rows):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=HEAD,lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return f.getvalue().encode("utf-8")

def analyze(prior,tw,otc,*,previous_hash=PRIOR_HASH,tw_raw=TW_RAW,tw_norm=TW_NORM,
            otc_raw=OTC_RAW,otc_norm=OTC_NORM):
    for directory in (prior,tw,otc):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Missing or unsafe prior source artifact")
    pm=json.loads((prior/"manifest.json").read_text())
    pq=json.loads((prior/"quality_gate.json").read_text())
    if (pm.get("state")!="TWO_ARCHIVED_LICENSED_SOURCES_CANDIDATE_ONLY"
        or pm.get("matching_codes")!=49 or pm.get("twse_transfer_note_rows")!=241
        or pm.get("full_market_backtest_enabled") is not False
        or pq.get("status")!="STOP_REVIEW_REQUIRED" or pq.get("errors")!=[]):
        raise ValueError("Historic source candidate gate failed")
    f=prior/"candidate_transfer_date_order.csv"
    if f.is_symlink() or not f.is_file():raise ValueError("Previous source missing")
    raw=f.read_bytes()
    if digest(raw)!=previous_hash or digest(raw)!=pm.get("output_sha256") or len(raw)!=pm.get("output_bytes"):
        raise ValueError("Pinned previous source SHA256/bytes mismatch")
    tw_rows,tm=load_snapshot(tw,"TWSE")
    otc_rows,om=load_snapshot(otc,"TPEX")
    for directory,market,expected_raw,expected_norm,count in (
        (tw,"TWSE",tw_raw,tw_norm,1099),(otc,"TPEX",otc_raw,otc_norm,897)):
        m=json.loads((directory/"manifest.json").read_text())
        if (m.get("raw_sha256")!=expected_raw or m.get("normalized_sha256")!=expected_norm
            or m.get("record_count")!=count or m.get("point_in_time_verified") is not False):
            raise ValueError("Corrected current snapshot original source pin mismatch")
    rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline="")))
    leads,stats=make_rows(rows,tw_rows,otc_rows)
    report=dict(schema_version=1,state="CURRENT_ID_ONLY_NO_HISTORICAL_VERIFICATION",
       prior_artifacts={"historical_source_run":43156698489,"current_twse_run":43124449227,
                        "current_tpex_run":43124449233},
       input_sha256={"source_candidates":digest(raw),"current_twse_original":tw_raw,
          "current_twse_normalized":tw_norm,"current_tpex_original":otc_raw,
          "current_tpex_normalized":otc_norm},
       statistics=stats,source_is_current_2026_snapshot=True,
       historical_tpex_company_id_missing=True,**{k:False for k in KEYS})
    return report,leads

def run(prior,tw,otc,out,**pins):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,rows=analyze(prior,tw,otc,**pins)
        data=csv_bytes(rows)
        (out/"49_current_registration_leads.csv").write_bytes(data)
        m.update(derived_sha256=digest(data),derived_bytes=len(data))
    except (ValueError,OSError,TypeError,KeyError,IndexError,UnicodeError) as exc:
        m=dict(schema_version=1,state="STOP_ERROR",error=str(exc)[:200],
               **{k:False for k in KEYS})
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return m

def verify(prior,tw,otc,out,**pins):
    errors=[]
    try:
        m=json.loads((out/"manifest.json").read_text())
        expected,rows=analyze(prior,tw,otc,**pins)
        if m.get("state")!=expected["state"]:errors.append("Unapproved current-only source state")
        for k in KEYS:
            if m.get(k) is not False:errors.append("False claim of historical issuer proof: "+k)
        for k,v in expected.items():
            if m.get(k)!=v:errors.append("Source replay metadata mismatch: "+k)
        p=out/"49_current_registration_leads.csv"
        if p.is_symlink() or not p.is_file():errors.append("Derived CSV missing or symlinked")
        else:
            b=p.read_bytes()
            if b!=csv_bytes(rows) or digest(b)!=m.get("derived_sha256") or len(b)!=m.get("derived_bytes"):
                errors.append("Derived CSV failed exact source replay")
    except (ValueError,OSError,TypeError,KeyError,IndexError,UnicodeError):
        errors.append("Cannot independently replay official source archives")
    q=dict(status="STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
       exit_code=2 if errors else 3,errors=errors,
       pending=["Current TWSE company registration ID cannot establish TPEx historical legal identity",
                "Old TPEx application CSV does not carry an official historical registration ID",
                "Current company name and listing date are retrospective; prohibit PIT feature leakage",
                "Need original TPEx exit and TWSE transfer notices plus security/class/session/PIT sources",
                "Never infer delisting from absence in a current snapshot; no return/PnL validation"],
       full_market_backtest_enabled=False,next_stage_started=False)
    (out/"quality_gate.json").write_text(json.dumps(q,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return q

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",required=True,type=Path)
    p.add_argument("--twse",required=True,type=Path)
    p.add_argument("--tpex",required=True,type=Path)
    p.add_argument("--out",type=Path,default=Path("current-registration-leads-output"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        v=verify(a.prior,a.twse,a.tpex,a.out)
        print(json.dumps(v,ensure_ascii=False));raise SystemExit(v["exit_code"])
    m=run(a.prior,a.twse,a.tpex,a.out)
    print(json.dumps({"state":m.get("state"),"statistics":m.get("statistics"),"error":m.get("error")},ensure_ascii=False))

if __name__=="__main__":main()
