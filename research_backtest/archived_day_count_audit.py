"""Six already-archived market-day code / OHLCV counts versus FSC monthly company counts.

Four-digit codes are NOT verified ordinary shares. This is a source-quality
diagnostic, not a historical membership coverage percentage or a backtest.
No network calls. Prior TPEx website raw data are never re-exported.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from io import StringIO
from pathlib import Path

from research_backtest.bulk_daily_discovery import SAMPLES, summarize
from research_backtest.bulk_daily_gate import evaluate as bulk_gate
from research_backtest.fsc_ogd103533_market_gate import evaluate as fsc_gate
from research_backtest.fsc_ogd103533_market_monthly import parse as fsc_parse

BULK_HASHES = (
"5a52158cf3b3494fda4a093882d8b4b6232275c778c2de59aff8763ede5d165c",
"f56b0813e7f4ec87ab54629dd386a5e96fd2d67c173889d178d092d59f8b5b3f",
"a5fa22a62d3778572bd7940c012912b5e6e1f9b8815f89002374c76aef6ad515",
"5a134d115619b7dc12b957b766c243a3760a8cc195dd6d22577363f3ae2116a9",
"d3bd2487e55018eb38563a9aa1812b4260513bfc3a4a134a29917c9163bfeb19",
"59e9ba804acaf14601813482727a468c56b2ef1717ff0cdac7cb189d2df9be8a",
)
FSC_SHA = "b9d7ed536f397f386e0291654b3ca03b77a5729da6d976fa7a8363591cbb5188"
COLUMNS = ("market","day","census_month","census_companies","price_table_rows",
"four_digit_codes","basic_valid_ohlcv_codes","unusable_ohlcv_codes",
"non_four_digit_rows","code_minus_monthly_companies",
"valid_ohlcv_minus_monthly_companies","ordinary_stock_verified",
"same_day_company_denominator_verified","coverage_rate")
FLAGS = ("full_market_backtest_enabled","historic_issuer_day_verified",
         "ordinary_stock_type_verified","pit_verified","market_halts_verified",
         "company_census_day_aligned_verified")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bar_valid(vals):
    try:
        o,h,l,c,v=[float(str(x).strip().replace(",","")) for x in vals]
    except (TypeError,ValueError):
        return False
    return all(math.isfinite(x) for x in (o,h,l,c,v)) and min(o,h,l,c)>0 and v>0 and h>=max(o,l,c) and l<=min(o,h,c)


def price_counts(raw,record):
    market=record["market"]
    repeat=summarize(raw,market,record["target"])
    if repeat.get("state")!="observed" or repeat.get("price_table")!=record["price_table"]:
        raise ValueError("Price table failed independent source replay")
    source=json.loads(raw.decode("utf-8-sig"))
    table=source["tables"][record["price_table"]["table_index"]]
    fields=[str(x).strip().replace(" ","").replace("\u3000","") for x in table["fields"]]
    needed=(("證券代號","開盤價","最高價","最低價","收盤價","成交股數") if market=="twse"
            else ("代號","開盤","最高","最低","收盤","成交股數"))
    if len(set(fields))!=len(fields) or not set(needed).issubset(fields):
        raise ValueError("Ambiguous historic price/volume columns")
    indices=[fields.index(x) for x in needed]
    seen=set()
    good=0
    other=0
    for row in table["data"]:
        if not isinstance(row,list) or len(row)!=len(fields):
            raise ValueError("Invalid historic source price row")
        code=str(row[indices[0]]).strip()
        if not re.fullmatch("[1-9][0-9]{3}",code):
            other+=1
            continue
        if code in seen:
            raise ValueError("Repeated code in one price table")
        seen.add(code)
        good+=bar_valid([row[i] for i in indices[1:]])
    if len(seen)!=record["price_table"]["four_digit_codes"] or len(table["data"])!=record["price_table"]["rows"]:
        raise ValueError("Price source manifest row counts changed")
    return len(table["data"]),len(seen),good,other


def compare(bulk,fsc,bulk_hashes=BULK_HASHES,fsc_sha=FSC_SHA):
    if len(bulk_hashes)!=len(SAMPLES):
        raise ValueError("Expected exactly six known raw source SHA256 digests")
    for path in (bulk,fsc):
        if path.is_symlink() or not path.is_dir():
            raise ValueError("Missing or symlinked prior artifact folder")
    bm=json.loads((bulk/"bulk_daily_manifest.json").read_text(encoding="utf-8"))
    fm=json.loads((fsc/"manifest.json").read_text(encoding="utf-8"))
    bq,fq=bulk_gate(bm,bulk),fsc_gate(fm,fsc)
    if bq["status"]!="STOP_REVIEW_REQUIRED" or bq["errors"] or fq["status"]!="STOP_REVIEW_REQUIRED" or fq["errors"]:
        raise ValueError("Original source integrity gates failed")
    fraw=fsc/"original.csv"
    if fraw.is_symlink() or digest(fraw.read_bytes())!=fsc_sha:
        raise ValueError("FSC original does not match pinned SHA256")
    months=fsc_parse(fraw.read_bytes())["rows"]
    census={r["month"]:r for r in months}
    if len(census)!=len(months):
        raise ValueError("Duplicate FSC year-month")
    rows=[]
    for i,(market,day,target) in enumerate(SAMPLES):
        item=bm["sources"][i]
        if (item.get("market"),item.get("day"),item.get("target"),item.get("state"))!=(market,day,target,"observed"):
            raise ValueError("Unexpected archived market-day or status")
        original=bulk/item["file"]
        if original.is_symlink() or not original.is_file():
            raise ValueError("Missing prior market-day original")
        raw=original.read_bytes()
        if digest(raw)!=bulk_hashes[i]:
            raise ValueError("Market-day raw SHA256 not pinned original")
        total,four,valid,other=price_counts(raw,item)
        month=day[:7]
        companies=census.get(month,{}).get("twse_count" if market=="twse" else "tpex_count")
        rows.append({"market":market,"day":day,"census_month":month,
            "census_companies":companies,"price_table_rows":total,
            "four_digit_codes":four,"basic_valid_ohlcv_codes":valid,
            "unusable_ohlcv_codes":four-valid,"non_four_digit_rows":other,
            "code_minus_monthly_companies":None if companies is None else four-companies,
            "valid_ohlcv_minus_monthly_companies":None if companies is None else valid-companies,
            "ordinary_stock_verified":"False","same_day_company_denominator_verified":"False",
            "coverage_rate":None})
    manifest={"schema_version":1,"state":"SIX_ARCHIVED_DAYS_ONLY",
        "source_runs":{"bulk":42842506926,"fsc":43146796047},
        "raw_market_day_sha256":list(bulk_hashes),"raw_fsc_sha256":fsc_sha,
        "sample_days":len(rows),"four_digit_total":sum(r["four_digit_codes"] for r in rows),
        "valid_ohlcv_total":sum(r["basic_valid_ohlcv_codes"] for r in rows),
        "invalid_ohlcv_total":sum(r["unusable_ohlcv_codes"] for r in rows),
        "count_exceeds_company_months":[r["day"]+":"+r["market"] for r in rows if r["code_minus_monthly_companies"] is not None and r["code_minus_monthly_companies"]>0],
        "coverage_rate":None,"census_is_monthly_not_matching_day":True,
        **{k:False for k in FLAGS}}
    return manifest,rows


def bytes_csv(rows):
    s=StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=COLUMNS,lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode("utf-8")


def run(bulk,fsc,out,**pins):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,rows=compare(bulk,fsc,**pins)
        data=bytes_csv(rows)
        (out/"six_day_counts.csv").write_bytes(data)
        m["output_sha256"]=digest(data)
        m["output_bytes"]=len(data)
    except (OSError,ValueError,TypeError,KeyError,IndexError) as e:
        m={"schema_version":1,"state":"STOP_ERROR","error":str(e)[:180],
           "coverage_rate":None,**{k:False for k in FLAGS}}
    (out/"manifest.json").write_text(json.dumps(m,sort_keys=True,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return m


def verify(bulk,fsc,out,**pins):
    errors=[]
    try:
        m=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        expected,rows=compare(bulk,fsc,**pins)
        if m.get("state")!="SIX_ARCHIVED_DAYS_ONLY":
            errors.append("Unexpected source state")
        for k in FLAGS:
            if m.get(k) is not False:
                errors.append("Unverified source/identity/return claim: "+k)
        for k,v in expected.items():
            if m.get(k)!=v:
                errors.append("Original replay mismatch: "+k)
        p=out/"six_day_counts.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Derived CSV missing/unsafe")
        else:
            data=p.read_bytes()
            if data!=bytes_csv(rows) or digest(data)!=m.get("output_sha256") or len(data)!=m.get("output_bytes"):
                errors.append("Derived CSV mismatch")
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        errors.append("Independent archived-source replay failed")
    result={"status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code":2 if errors else 3,"errors":errors,
        "pending":["Same-month FSC company counts are not same-day common-stock counts",
                   "Four-digit code does not verify ordinary-share status",
                   "Invalid OHLCV cannot be classified as suspension, delisting or absence",
                   "Full 2006-2025 issuer-day and prices cannot be inferred from six days",
                   "Only derived counts output; no redistribution of TPEx raw website data"],
        "full_market_backtest_enabled":False,"next_stage_started":False}
    (out/"quality_gate.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bulk",type=Path,required=True)
    p.add_argument("--fsc",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("archived-day-count-output"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        v=verify(a.bulk,a.fsc,a.out)
        print(json.dumps(v,ensure_ascii=False))
        raise SystemExit(v["exit_code"])
    m=run(a.bulk,a.fsc,a.out)
    print(json.dumps({k:m.get(k) for k in ("state","sample_days","four_digit_total","valid_ohlcv_total","invalid_ohlcv_total","count_exceeds_company_months","error")},ensure_ascii=False))


if __name__=="__main__":
    main()
