"""Independent replay of PRIVATE FinMind Free source discovery artifacts.

Never infer original delisting coverage is whole-market or adjusted
issuer-day investable price history. Errors are fail-closed.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from research_backtest.free_historic_market_evidence import (
    PLAN,LOCKS,EIGHT,LICENSE,canon,sha,inspect_rows,derive_summary,
)


def replay(root:Path):
    errors=[]
    try:
        if root.is_symlink() or not root.is_dir():
            raise ValueError("Source inventory absent or symlinked")
        file=root/"manifest.json"
        if file.is_symlink() or not file.is_file():
            raise ValueError("Required provider source manifest absent/unsafe")
        original=json.loads(file.read_text(encoding="utf-8"))
        expected_plan=[dict(key=k,dataset=d,data_id=i,start_date=s,end_date=e)
                       for k,d,i,s,e in PLAN]
        if original.get("state")!="FREE_NONCOMMERCIAL_MARKET_EXIT_ACTION_BENCHMARK_SOURCE_INVENTORY_ONLY":
            errors.append("Unexpected source authorization state")
        if original.get("schema_version")!=1 or original.get("license")!=LICENSE:
            errors.append("Provider source provenance/licensing declaration drift")
        if original.get("fixed_plan")!=expected_plan:
            errors.append("Historical source request plan altered after research")
        for required in ("private_source_canonical_json_not_original_http_response_bytes",
                         "fixed_requests_preplanned_before_new_observations",
                         "zero_paid_bulk_stock_price_requests",
                         "finmind_delisting_source_not_verified_historical_issuer_day_census",
                         "free_benchmark_index_not_individual_stock_total_return",
                         "partial_corporate_action_reference_not_full_adjustment"):
            if original.get(required) is not True:
                errors.append("Misleading archived source authorization: "+required)
        for key in LOCKS:
            if original.get(key) is not False:
                errors.append("Unsupported issuer-day/actions/strategy approval "+key)
        entries=original.get("requests")
        if not isinstance(entries,list) or len(entries)!=len(PLAN):
            raise ValueError("Incorrect number of predeclared historical source queries")
        reconstructed=[]
        for entry,(key,dataset,code,start,end) in zip(entries,PLAN):
            expected={"key":key,"dataset":dataset,"data_id":code,"start_date":start,
                      "end_date":end}
            if not isinstance(entry,dict) or any(entry.get(k)!=v for k,v in expected.items()):
                errors.append("Source row request identity mismatch: "+key)
                continue
            state=entry.get("status")
            if state=="SOURCE_REPLAYABLE":
                if entry.get("path")!=f"private_provider_data/{key}.json":
                    errors.append("Source path replaced "+key)
                    continue
                p=root/entry["path"]
                if p.is_symlink() or not p.is_file():
                    errors.append("Source missing or symlinked "+key)
                    continue
                raw=p.read_bytes()
                if sha(raw)!=entry.get("sha256") or len(raw)!=entry.get("bytes"):
                    errors.append("Original canonical source hash mismatch "+key)
                    continue
                try:
                    loaded=json.loads(raw.decode("utf-8"))
                    if canon(loaded)!=raw:
                        raise ValueError("Source data not canonical")
                    observed=inspect_rows((key,dataset,code,start,end),loaded)
                    if observed!=entry.get("observed"):
                        errors.append("Source raw rows disagree with reported coverage "+key)
                except (ValueError,TypeError,KeyError,OverflowError):
                    errors.append("Source schema could not replay "+key)
            elif state=="SOURCE_UNAVAILABLE_REVIEW":
                if entry.get("failure_type") not in (
                    "RuntimeError","ValueError","KeyError","OSError","OverflowError","TypeError"):
                    errors.append("Provider unavailable without verifiable error type "+key)
                if entry.get("observed") is not None or entry.get("path") is not None:
                    errors.append("Unavailable provider falsely lists recovered source "+key)
            else:
                errors.append("Unrecognized source retrieval status "+key)
            reconstructed.append(entry)
        if len(reconstructed)!=len(PLAN):
            errors.append("Missing or reordered provider source results")
        elif original.get("summary")!=derive_summary(reconstructed):
            errors.append("Historical coverage summary not deterministic from sources")
        summary=original.get("summary") or {}
        if (summary.get("datasets_response_ok",0)<1 or not (
            (summary.get("delisted_2006_2025_source_rows") or 0)>0
            or summary.get("benchmarks_usable") is True
            or (summary.get("reduction_8code_observations") or 0)>0
            or (summary.get("global_split_source_rows") or 0)>0
            or (summary.get("global_parvalue_source_rows") or 0)>0)):
            errors.append("No useful independently replayed historical source evidence")
    except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError) as exc:
        errors.append("Unusable source directory/manifest: "+type(exc).__name__)
    status="STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED"
    return {
        "status":status,
        "exit_code":2 if errors else 3,
        "errors":errors,
        "pending":[
            "FinMind Free sources PRIVATE NONCOMMERCIAL; raw-provider files not redistributed/public",
            "Delisting table 2001+ is retrospective code/date lead, NOT complete historic daily listed/OTC ordinary share census or issuer PIT",
            "Global par-value and split datasets can have coverage limitations; missing is not proven absence",
            "2011-start reduction references do not establish all pre-2011 corporate actions or total returns",
            "TAIEX and TPEx are market return benchmarks, not stock total-return adjustment or trade fills",
            "Official TWSE/TPEx membership, identities, all corporate actions, session halts, true execution and net PnL remain unverified",
            "Absent individual datasets are explicitly SOURCE_UNAVAILABLE_REVIEW; no API tier bypass or invented zeros",
        ],
        "historical_security_pit_verified":False,
        "can_run_full_market_backtest":False,
        "commercial_use_or_public_raw_distribution_authorized":False,
    }


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,default=Path("finmind-free-market-history-evidence"))
    args=p.parse_args()
    result=replay(args.input)
    (args.input/"quality_gate.json").write_text(
        json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False))
    raise SystemExit(result["exit_code"])


if __name__=="__main__":
    main()
