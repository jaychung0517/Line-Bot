"""Obtain two *current* OGD v1 listed/OTC issuer masters, not historical PIT.

Licensed current master datasets:
 https://data.gov.tw/dataset/18419   https://data.gov.tw/dataset/25036
Only two URLs, no cookies, token, paid data, historical date crawling or trading.
Original CSV bytes are saved PRIVATE with SHA, manifest and verification.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.request

SCHEMA = "P0_Y1_OGD_CURRENT_COMPANY_MASTER_V1"
SOURCES = {
 "TWSE":("https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv","18419","上市日期"),
 "TPEX":("https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv","25036","上櫃日期"),
}
MAX_BYTES=7_000_000


def sha(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest()


def decode_csv(raw:bytes)->tuple[str,list[dict]]:
    # Original files may be UTF-8-BOM or CP950; preserve raw independently.
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("Empty or oversized provider original")
    txt=None
    enc=None
    for encoding in ("utf-8-sig","cp950","big5"):
        try:
            txt=raw.decode(encoding)
            enc=encoding
            break
        except UnicodeDecodeError:
            continue
    if txt is None:
        raise ValueError("Unsupported original CSV encoding")
    reader=csv.DictReader(io.StringIO(txt))
    if reader.fieldnames is None:
        raise ValueError("CSV header absent")
    header=[x.strip().lstrip("\ufeff") for x in reader.fieldnames if x]
    if any(x is None for x in reader.fieldnames):
        raise ValueError("Blank source header")
    rows=[]
    for row in reader:
        if None in row:
            raise ValueError("CSV overflow fields / separator shift")
        rows.append({str(k).strip().lstrip("\ufeff"):str(v or "").strip()
                     for k,v in row.items()})
    if len(rows)<100 or len(rows)>8000:
        raise ValueError("Unexpected active-issuer source record count")
    return enc,rows


def inspect(market:str,raw:bytes)->dict:
    if market not in SOURCES:
        raise ValueError("Unknown government source market")
    enc,rows=decode_csv(raw)
    date_col=SOURCES[market][2]
    columns={"公司代號","公司名稱","營利事業統一編號",date_col,"出表日期"}
    if not columns.issubset(set(rows[0])):
        raise ValueError("Missing required official legal company identity fields")
    codes=set()
    blank_tax=0
    missing_listed=0
    dates=set()
    for row in rows:
        code=row["公司代號"]
        if not re.fullmatch(r"[0-9A-Za-z]{4,8}",code):
            raise ValueError("Bad company code")
        if code in codes:
            raise ValueError("Repeated company code; cannot assume same issuer")
        codes.add(code)
        if not row["公司名稱"]:
            raise ValueError("No company name")
        tax=row["營利事業統一編號"]
        if not tax:blank_tax+=1
        elif not re.fullmatch(r"[0-9]{8}",tax):
            raise ValueError("Invalid tax business ID schema")
        if not row[date_col]:missing_listed+=1
        if row["出表日期"]: dates.add(row["出表日期"])
    return {
      "government_ogd_v1_dataset":SOURCES[market][1],
      "market":market, "original_encoding":enc,
      "company_rows":len(rows), "distinct_company_codes":len(codes),
      "blank_business_id":blank_tax,"blank_venue_entry_date":missing_listed,
      "report_source_dates":sorted(dates)[:20],
      "report_source_dates_are_real_source_values_not_processing_timestamp":True,
      "positive_membership_only_at_source_reporting_asof_not_full_2025_2026_PIT":True,
      "includes_issuer_business_identifiers_private_raw_only":True,
    }


def fetch(market:str,opener=urllib.request.urlopen)->bytes:
    if market not in SOURCES:
        raise ValueError("Unapproved provider endpoint")
    uri=SOURCES[market][0]
    req=urllib.request.Request(uri,headers={
      "User-Agent":"TW-Y1-P0-OGD-Licensed-Current-Issuer-QA/1.0",
      "Accept":"text/csv,application/octet-stream"})
    with opener(req,timeout=40) as res:
        actual=res.geturl()
        if actual != uri:
            raise ValueError("Official CSV endpoint redirected; needs source review")
        body=res.read(MAX_BYTES+1)
    if len(body)>MAX_BYTES:
        raise ValueError("Provider raw response too large")
    return body


def collect(folder:Path,provider=fetch)->dict:
    folder.mkdir(parents=True,exist_ok=False)
    rawdir=folder/"original";rawdir.mkdir()
    evidence=[]
    for market in ("TWSE","TPEX"):
        raw=provider(market)
        # preserve raw before source parser may fail; fail closed on schema drift.
        file=f"original/{market}_t187ap03_current.csv"
        (folder/file).write_bytes(raw)
        summary=inspect(market,raw)
        evidence.append({
          "market":market,"source_url":SOURCES[market][0],
          "ogd_v1_dataset":SOURCES[market][1],"raw_file":file,
          "raw_bytes":len(raw),"raw_sha256":sha(raw),
          "observed":summary})
    manifest={
      "schema":SCHEMA,"sources":evidence,
      "source_contract":"Current company registry with source reporting date and UBN, NOT historical issuer-day complete",
      "historical_2025_2026_positive_issuer_day_verified":False,
      "source_only_no_stock_strategy":True,
      "quality_gate":"STOP_REVIEW_REQUIRED"}
    (folder/"manifest.json").write_text(
      json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
      encoding="utf-8")
    verify(folder)
    return manifest


def verify(folder:Path)->dict:
    manifest=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema")!=SCHEMA or manifest.get("quality_gate")!="STOP_REVIEW_REQUIRED":
        raise ValueError("P0 source-only gate corrupted")
    if [x["market"] for x in manifest.get("sources",[])]!=["TWSE","TPEX"]:
        raise ValueError("Incomplete company-market source pair")
    totals={}
    for item in manifest["sources"]:
        market=item["market"]
        if item["source_url"]!=SOURCES[market][0] or item["ogd_v1_dataset"]!=SOURCES[market][1]:
            raise ValueError("Source license or origin changed")
        expected=f"original/{market}_t187ap03_current.csv"
        if item["raw_file"]!=expected:
            raise ValueError("Unsafe source reference")
        file=folder/expected
        if file.is_symlink() or not file.is_file():
            raise ValueError("Original provider CSV missing")
        data=file.read_bytes()
        if sha(data)!=item["raw_sha256"] or len(data)!=item["raw_bytes"]:
            raise ValueError("Original provider CSV SHA tampered")
        now=inspect(market,data)
        if now!=item["observed"]:
            raise ValueError("Derived issuer summary changed")
        totals[market]=now["company_rows"]
    return {"originals_SHA_verified":True,"company_rows_by_market":totals,
            "historical_PIT_ordinary_issuer_day_denominator":"UNKNOWN",
            "gate":"STOP_REVIEW_REQUIRED"}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    print(json.dumps(verify(a.out) if a.verify else collect(a.out),
                     ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
