"""Cross-source historical terminated-code candidate audit, noncommercial private.

FinMind retrospective 2001+ code/date list vs OFFICIAL TWSE retrospective
terminated code/date list; neither is a PIT security-by-day universe.
Code/date matching ONLY: NEVER match names (ex-post renamed).
"""
from __future__ import annotations
import argparse,csv,datetime as dt,hashlib,io,json,re
from collections import Counter
from pathlib import Path

FIN_RUN=43184879171
TWSE_RUN=43011367739
PIN={
    "fin_manifest":"9dc5e3d8ec429164d634646b96bb10fbe3cd7f03ccc37e090db9a5f4fabf2f04",
    "fin_exit":"bbc96d22e33cef85583c40bd4e66032018ce2af4306ff6c7dc8b56c15c4d39aa",
    "fin_gate":"dd90a43515a64c699a07a2c896dd793811ce31263cf66f1de34bf91d03660496",
    "twse_manifest":"c13c1730b3dcfeb00d587b8c03a37a89141dad4f2d19951d5b64e8fb0fedccfa",
    "twse_csv":"d62fc81d70841f8096481d3d02cf07cf0aa46e878efda405601cdcd16d7d79ab",
    "twse_gate":"04c1fd10e5e40748f75205d1a988549cd6d68725197e51574c83a46ccbe8d13f",
}
START="2006-01-01"
END="2025-12-31"
FIELDS=("stock_id","finmind_exit_date","twse_official_exit_date",
        "code_exit_alignment","historic_equity_security_type_verified",
        "true_issuer_identity_verified","historic_listed_ordinary_share_day_verified",
        "historical_venue_at_exit_verified")
FLAGS=("complete_twse_tpex_issuer_day_census_verified",
       "retrospective_name_is_point_in_time_verified",
       "ordinary_share_security_type_verified",
       "historic_market_venue_verified_for_finmind_only",
       "security_first_tradable_listing_day_verified",
       "all_corporate_actions_adjusted",
       "full_market_strategy_pnl_verified")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def read_verified(root:Path,path:str,hash_expected:str)->bytes:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Archived historic provider folder absent or symlinked")
    file=root/path
    if file.is_symlink() or not file.is_file():
        raise ValueError("Archived source file absent or symlinked: "+path)
    data=file.read_bytes()
    if sha(data)!=hash_expected:
        raise ValueError("Original provider file immutable SHA256 changed: "+path)
    return data


def is_candidate_code(code:str)->bool:
    """Strict candidate code FORM only. This does not certify equity class."""
    return bool(re.fullmatch(r"[0-9]{4}",code)) and not code.startswith(("00","91"))


def canonical_csv(rows):
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key:row[key] for key in FIELDS})
    return f.getvalue().encode("utf-8")


def cross_sources(finmind_rows,twse_rows):
    """Preserve ALL matched and unmatched code leads; exact date agreement."""
    fin={}
    twse={}
    for source,rows,target,date_field in (
        ("FinMind",finmind_rows,fin,"date"),
        ("OfficialTWSE",twse_rows,twse,"delisted_date")):
        for item in rows:
            if not isinstance(item,dict):
                raise ValueError("Provider row not a record: "+source)
            code=str(item["stock_id"])
            date=str(item[date_field])
            dt.date.fromisoformat(date)
            if not (START<=date<=END):
                continue
            if code in target:
                raise ValueError("Multiple dated exits for same code require episode-level adjudication")
            target[code]=date
    f={code:date for code,date in fin.items() if is_candidate_code(code)}
    t={code:date for code,date in twse.items() if is_candidate_code(code)}
    records=[]
    for code in sorted(set(f)|set(t)):
        fdate=f.get(code)
        tdate=t.get(code)
        category=("BOTH_DATE_AGREE" if fdate and tdate and fdate==tdate
                  else "BOTH_DATE_CONFLICT_REVIEW" if fdate and tdate
                  else "FINMIND_ONLY_VENUE_UNVERIFIED" if fdate
                  else "OFFICIAL_TWSE_ONLY_CODE_REVIEW")
        records.append({
            "stock_id":code,
            "finmind_exit_date":fdate or "",
            "twse_official_exit_date":tdate or "",
            "code_exit_alignment":category,
            "historic_equity_security_type_verified":False,
            "true_issuer_identity_verified":False,
            "historic_listed_ordinary_share_day_verified":False,
            "historical_venue_at_exit_verified":category.startswith("BOTH_")
                or category=="OFFICIAL_TWSE_ONLY_CODE_REVIEW",
        })
    counts=Counter(row["code_exit_alignment"] for row in records)
    by_year={
        "finmind":dict(sorted(Counter(date[:4] for date in f.values()).items())),
        "official_twse":dict(sorted(Counter(date[:4] for date in t.values()).items())),
        "both_agree":dict(sorted(Counter(r["finmind_exit_date"][:4] for r in records
            if r["code_exit_alignment"]=="BOTH_DATE_AGREE").items())),
    }
    summary={
        "finmind_historic_all_code_rows":len(fin),
        "twse_historic_all_code_rows":len(twse),
        "finmind_code_format_candidate_n":len(f),
        "twse_code_format_candidate_n":len(t),
        "finmind_discarded_noncandidate_format_n":len(fin)-len(f),
        "twse_discarded_noncandidate_format_n":len(t)-len(t),
        "union_code_format_candidate_n":len(records),
        "concordant_same_code_same_exit_day_n":counts["BOTH_DATE_AGREE"],
        "source_exit_date_conflict_n":counts["BOTH_DATE_CONFLICT_REVIEW"],
        "finmind_only_venue_unverified_n":counts["FINMIND_ONLY_VENUE_UNVERIFIED"],
        "twse_only_code_review_n":counts["OFFICIAL_TWSE_ONLY_CODE_REVIEW"],
        "dated_histogram_by_source":by_year,
        "official_twse_only_codes":[r["stock_id"] for r in records
                                   if r["code_exit_alignment"]=="OFFICIAL_TWSE_ONLY_CODE_REVIEW"],
        "source_date_matches_do_not_prove_historic_issuer_pit":True,
        "excluded_etf_dr_and_other_code_leads_are_not_denied_historical_exists":True,
    }
    summary["twse_discarded_noncandidate_format_n"]=len(twse_filtered_universe(twse))-len(t)
    if len(records)!=sum(counts.values()):
        raise ValueError("Union/differences not reconcilable")
    return records,summary


def twse_filtered_universe(rows):
    return {str(r["stock_id"]) for r in rows if
            START<=str(r.get("delisted_date",""))<=END}


def originals(finroot:Path,troot:Path):
    fin_manifest=json.loads(read_verified(finroot,"manifest.json",PIN["fin_manifest"]))
    fin_gate=json.loads(read_verified(finroot,"quality_gate.json",PIN["fin_gate"]))
    fin_rows=json.loads(read_verified(finroot,"private_provider_data/delisting_all.json",PIN["fin_exit"]))
    twse_manifest=json.loads(read_verified(troot,"manifest.json",PIN["twse_manifest"]))
    twse_gate=json.loads(read_verified(troot,"quality_gate.json",PIN["twse_gate"]))
    original_csv=read_verified(troot,"delisted_observations.csv",PIN["twse_csv"])
    twse_rows=list(csv.DictReader(io.StringIO(original_csv.decode("utf-8-sig"),newline="")))
    if (fin_manifest.get("state")!="FREE_NONCOMMERCIAL_MARKET_EXIT_ACTION_BENCHMARK_SOURCE_INVENTORY_ONLY"
        or fin_manifest.get("summary",{}).get("delisted_2006_2025_source_distinct_codes")!=350
        or fin_gate.get("status")!="STOP_REVIEW_REQUIRED" or fin_gate.get("errors")!=[]
        or twse_manifest.get("observations")!=265
        or twse_manifest.get("state")!="observed"
        or twse_gate.get("errors")!=[]):
        raise ValueError("Original two independent historical source gates invalid")
    if (fin_manifest["requests"][0]["key"]!="delisting_all"
        or fin_manifest["requests"][0]["sha256"]!=PIN["fin_exit"]
        or twse_manifest.get("csv_sha256")!=PIN["twse_csv"]):
        raise ValueError("Source origin/dataset file SHA does not correspond")
    return fin_rows,twse_rows


def derive(finroot:Path,troot:Path):
    fin,twse=originals(finroot,troot)
    rows,summary=cross_sources(fin,twse)
    return {
        "schema_version":1,
        "state":"TWSE_FINMIND_RETROSPECTIVE_DELIST_CODE_CROSSCHECK_ONLY",
        "source_runs":{"finmind":FIN_RUN,"official_twse":TWSE_RUN},
        "source_file_sha256":PIN,
        "date_window":{"first":START,"last":END},
        "finmind_source_is_noncommercial_private":True,
        "issuer_company_name_comparisons_intentionally_excluded_to_prevent_expost_name_lookahead":True,
        "code_format_filter_does_not_certify_common_share_or_primary_market":True,
        "unmatched_finmind_not_assumed_tpex":True,
        "post_2025_exit_codes_must_not_be_excluded_from_2025_active_universe":True,
        "summary":summary,
        **{k:False for k in FLAGS},
    },rows


def run(finroot:Path,troot:Path,out:Path):
    out.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=derive(finroot,troot)
        data=canonical_csv(rows)
        (out/"historic_exit_code_candidate_crosswalk.csv").write_bytes(data)
        manifest["derived_csv_sha256"]=sha(data)
        manifest["derived_csv_bytes"]=len(data)
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError) as e:
        manifest={"schema_version":1,"state":"STOP_ERROR","reason":str(e)[:210],
                  **{k:False for k in FLAGS}}
    (out/"manifest.json").write_text(json.dumps(
        manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return manifest


def verify(finroot:Path,troot:Path,out:Path):
    errors=[]
    try:
        observed=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        expected,rows=derive(finroot,troot)
        for key,val in expected.items():
            if observed.get(key)!=val:
                errors.append("Cross-source historical candidate replay mismatch: "+key)
        if observed.get("state")!=expected["state"]:
            errors.append("Cross-source study state unauthorized")
        for k in FLAGS:
            if observed.get(k) is not False:
                errors.append("Unverified historic security/common-share/PIT assertion: "+k)
        ledger=out/"historic_exit_code_candidate_crosswalk.csv"
        if ledger.is_symlink() or not ledger.is_file():
            errors.append("Derived historic code crosswalk missing or symlinked")
        else:
            blob=ledger.read_bytes()
            if (blob!=canonical_csv(rows) or sha(blob)!=observed.get("derived_csv_sha256")
                or len(blob)!=observed.get("derived_csv_bytes")):
                errors.append("Source derived crosswalk mutated after replay")
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError):
        errors.append("One or both original independently archived sources failed SHA replay")
    result={
        "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code":2 if errors else 3,"errors":errors,
        "pending":[
            "262 union codes are CANDIDATES only; not verified historic ordinary equity or legal issuer IDs",
            "FinMind-only code leads are NOT necessarily TPEx; official TPEx historical delisted evidence still needed",
            "Current name labels in historical retrospective sources can encode future renames (PIT look-ahead)",
            "Listing start/session and complete 2006-2025 issuer-day universe remain unknown even with exit dates",
            "Past trading days, capital-action adjustment, price histories, viable open fills and benchmark net PnL not proven",
            "No selection of best pattern or commercial FinMind Free scanner use authorized",
        ],
        "historical_security_master_pit_verified":False,
        "ordinary_common_stock_and_venue_verified":False,
        "full_market_volume_pattern_profitability_verified":False,
    }
    (out/"quality_gate.json").write_text(json.dumps(
        result,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--finmind",type=Path,required=True)
    p.add_argument("--twse",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        gate=verify(a.finmind,a.twse,a.out)
        print(json.dumps(gate,ensure_ascii=False))
        raise SystemExit(gate["exit_code"])
    m=run(a.finmind,a.twse,a.out)
    print(json.dumps({"state":m.get("state"),"summary":m.get("summary"),
                      "reason":m.get("reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
