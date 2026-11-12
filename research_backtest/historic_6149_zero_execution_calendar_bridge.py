"""OFFLINE 6149 official zero-trade quote days vs FinMind normalized observed bars.

Exact SHA-pinned PRIVATE NONCOMMERCIAL original 16-price source + publicly
sourced TPEx six historical months. No new market-data HTTP. The original
2008-06-20 -> 2008-07-07 observed-bar jump is an illustration, NOT an original
red+2x trading signal. Never create prices on zero-trade quote dates.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from datetime import date
from pathlib import Path

PRICE_SOURCE_SHA = "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
OFFICIAL_TPEX_SOURCE_SHA = "5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd"
STOCK = "6149"
MONTHS = ("2008/06/01", "2008/07/01")
STATE = "HISTORIC_6149_OFFICIAL_ZERO_EXECUTIONS_VS_NEXT_VALID_OBSERVED_STOCK_BAR"
FIELDS = (
    "date", "official_roc_date", "source_official_response_sha256",
    "official_reported_volume_thousand_shares", "official_quote_open",
    "official_quote_close", "private_provider_raw_volume_shares",
    "private_provider_raw_open", "private_provider_raw_close",
    "private_normalized_valid_bar_exists", "session_observation_class",
    "do_not_fabricate_execution_price", "actual_exchange_session_status_verified",
)


def hash_bytes(b):
    return hashlib.sha256(b).hexdigest()


def canon(x):
    return (json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def parse_roc(s):
    parts = s.split("/")
    if (len(parts) != 3 or not all(p.isdigit() for p in parts)
        or parts[0] != "97" or len(parts[1]) != 2 or len(parts[2]) != 2):
        raise ValueError("Unexpected historical official ROC quote date or wrong 2008 issuer-month")
    d = date(int(parts[0])+1911,int(parts[1]),int(parts[2]))
    return d.isoformat()


def original_archive(raw, pinned_sha):
    if hash_bytes(raw) != pinned_sha:
        raise ValueError("Original source ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() is not None or len(set(z.namelist())) != len(z.namelist()):
            raise ValueError("Original private archive CRC or unique filenames failed")
        if "manifest.json" not in z.namelist():
            raise ValueError("Original archive missing source manifest")
        return {k:z.read(k) for k in z.namelist()}


def verify_inner(raw_data, info):
    name = info["path"]
    blob = raw_data.get(name)
    if (blob is None or hash_bytes(blob)!=info["sha256"]
        or len(blob)!=info["bytes"]):
        raise ValueError("Original private source inner file SHA or length changed: "+name)
    return blob


def parse_original_6149(price):
    manifest=json.loads(price["manifest.json"])
    cases=manifest["quality"]
    if len(cases)!=16 or sum(c["valid_bars"] for c in cases)!=26363:
        raise ValueError("Original price 16-code 26,363 valid K denominator changed")
    one=[x for x in cases if x["stock_id"]==STOCK]
    if len(one)!=1 or one[0]["valid_bars"]!=1060 or one[0]["events_red_2x_after_500_bars"]!=75:
        raise ValueError("Original 6149 source pilot denominator changed")
    item=one[0]
    raw=json.loads(verify_inner(price,item["provider_source"]))
    normalized=list(csv.DictReader(io.StringIO(
        verify_inner(price,item["normalized_price"]).decode("utf-8"),newline="")))
    events=list(csv.DictReader(io.StringIO(
        verify_inner(price,item["derived_events"]).decode("utf-8"),newline="")))
    if len(raw)!=1079 or len(normalized)!=1060 or len(events)!=75:
        raise ValueError("Original 6149 raw/normalized/events source is incomplete")
    if "2008-06-20" in str(events):
        raise ValueError("June 20 was not an original selected signal; cannot label example as signal")
    rs={r["date"]:r for r in raw}
    ns={r["date"]:r for r in normalized}
    if len(rs)!=len(raw) or len(ns)!=len(normalized):
        raise ValueError("Original source duplicate date detected")
    return rs,ns


def parse_official_months(official):
    manifest=json.loads(official["manifest.json"])
    if manifest.get("requested")!=7 or manifest.get("blocked") is not False:
        raise ValueError("Previous original TPEx source report incomplete")
    months=[]
    for month in MONTHS:
        entries=[r for r in manifest["originals"]
                 if r.get("kind")=="monthly_code_6149_"+month]
        if len(entries)!=1:
            raise ValueError("Original TPEx expected 6149 single-code month missing")
        item=entries[0]
        b=official.get(item["source"])
        if (item.get("http")!=200 or b is None or
            hash_bytes(b)!=item["sha256"] or len(b)!=item["bytes"]):
            raise ValueError("Original official TPEx quote response changed")
        obj=json.loads(b)
        if obj.get("code")!=STOCK or obj.get("stat")!="ok" or not isinstance(obj.get("tables"),list):
            raise ValueError("Wrong TPEx official original stock quote response")
        rows=obj["tables"][0]["data"]
        expected=21 if month=="2008/06/01" else 22
        if len(rows)!=expected:
            raise ValueError("Original official June/July row denominator changed")
        for row in rows:
            if len(row)<7:
                raise ValueError("Original official row too short")
            obs={
                "date":parse_roc(str(row[0])),
                "official_roc_date":row[0],
                "source_official_response_sha256":item["sha256"],
                "official_reported_volume_thousand_shares":int(str(row[1]).replace(",","")),
                "official_quote_open":None if row[3]=="--" else float(str(row[3]).replace(",","")),
                "official_quote_close":None if row[6]=="--" else float(str(row[6]).replace(",","")),
            }
            months.append(obs)
    if len(months)!=43 or len({x["date"] for x in months})!=43:
        raise ValueError("Official historical month date/row identity drift")
    if any(a["date"]>=b["date"] for a,b in zip(months,months[1:])):
        raise ValueError("Original official June/July rows not chronological")
    return months


def compute(raw_price_zip,raw_official_zip):
    price=original_archive(raw_price_zip, PRICE_SOURCE_SHA)
    official=original_archive(raw_official_zip,OFFICIAL_TPEX_SOURCE_SHA)
    original,normalized=parse_original_6149(price)
    official_days=parse_official_months(official)
    matched=[]
    streak=0; longest=0; longest_first=None;longest_last=None
    current_first=None
    for item in official_days:
        day=item["date"]
        original_row=original.get(day)
        if original_row is None:
            raise ValueError("Official June/July report date absent from frozen FinMind RAW provider source")
        rawvol=int(original_row["Trading_Volume"])
        rawopen=float(original_row["open"])
        rawclose=float(original_row["close"])
        vol=item["official_reported_volume_thousand_shares"]
        no_price=item["official_quote_open"] is None and item["official_quote_close"] is None
        if vol==0 and no_price:
            if rawvol!=0 or rawopen!=0 or rawclose!=0 or day in normalized:
                raise ValueError("Official zero-trade/missing price not matched by 0/0/0 raw and excluded normalized bar")
            kind="OFFICIAL_ZERO_EXECUTION_NO_PRICE_RAW_0_NORMALIZED_ABSENT"
            if not streak:current_first=day
            streak+=1
            if streak>longest:
                longest=streak;longest_first=current_first;longest_last=day
        elif vol>0 and not no_price:
            if day not in normalized or rawvol<=0 or not (rawopen>0 and rawclose>0):
                raise ValueError("Original positive-trade official quote missing valid provider bar")
            n=normalized[day]
            if (not math.isclose(rawopen,item["official_quote_open"],abs_tol=1e-8)
                or not math.isclose(rawclose,item["official_quote_close"],abs_tol=1e-8)
                or not math.isclose(float(n["open"]),rawopen,abs_tol=1e-8)
                or not math.isclose(float(n["close"]),rawclose,abs_tol=1e-8)
                or abs(rawvol-1000*vol)>500):
                raise ValueError("Original positive quote/price/volume source discrepancy")
            kind="OFFICIAL_POSITIVE_EXECUTION_VALID_PRICE_K"
            streak=0
        else:
            raise ValueError("Official quote has mixed zero/price values and must fail closed")
        matched.append({
            **item,"private_provider_raw_volume_shares":rawvol,
            "private_provider_raw_open":rawopen,
            "private_provider_raw_close":rawclose,
            "private_normalized_valid_bar_exists":day in normalized,
            "session_observation_class":kind,
            "do_not_fabricate_execution_price":True,
            "actual_exchange_session_status_verified":False,
        })
    n_zero=sum("ZERO_EXECUTION" in r["session_observation_class"] for r in matched)
    n_price=sum("POSITIVE_EXECUTION" in r["session_observation_class"] for r in matched)
    if (n_zero,n_price,longest,longest_first,longest_last)!=(12,31,10,"2008-06-23","2008-07-04"):
        raise ValueError("Prior 43 official 6149 day source counts/streak not reproducible")
    price_dates=sorted(normalized)
    if "2008-06-20" not in normalized or "2008-07-07" not in normalized:
        raise ValueError("Previously observed original 6149 discontinuity changed")
    i=price_dates.index("2008-06-20")
    if price_dates[i+1]!="2008-07-07":
        raise ValueError("Historical next valid K date no longer 2008-07-07")
    idx=next(i for i,r in enumerate(matched) if r["date"]=="2008-06-20")
    inter=matched[idx+1:next(i for i,r in enumerate(matched) if r["date"]=="2008-07-07")]
    if len(inter)!=10 or any(r["session_observation_class"]!="OFFICIAL_ZERO_EXECUTION_NO_PRICE_RAW_0_NORMALIZED_ABSENT" for r in inter):
        raise ValueError("10 source official zero-execution report days between consecutive valid bars did not replay")
    official_h={str(h):matched[idx+h]["date"] for h in (1,3,5,10)}
    valid_h={str(h):price_dates[i+h] for h in (1,3,5,10)}
    if (official_h!={"1":"2008-06-23","3":"2008-06-25","5":"2008-06-27","10":"2008-07-04"}
        or valid_h!={"1":"2008-07-07","3":"2008-07-10","5":"2008-07-14","10":"2008-07-22"}):
        raise ValueError("Source observed-stock-bar vs official zero-execution date horizon drifted")
    buf=io.StringIO(newline="")
    wr=csv.DictWriter(buf,fieldnames=FIELDS,lineterminator="\n")
    wr.writeheader();wr.writerows(matched)
    ledger=buf.getvalue().encode("utf8")
    m={
        "schema_version":1,"state":STATE,
        "original_provider_zip_sha256":PRICE_SOURCE_SHA,
        "official_tpex_months_zip_sha256":OFFICIAL_TPEX_SOURCE_SHA,
        "original_16_code_normalized_valid_bars_unchanged":26363,
        "original_16_code_red_2x_events_unchanged":2232,
        "original_6149_red_2x_events_unchanged":75,
        "source_official_quote_day_rows":len(matched),
        "official_positive_execution_quote_rows":n_price,
        "official_zero_execution_no_price_rows":n_zero,
        "raw_FinMind_price_rows_cover_all_43_official_dates":True,
        "original_normalized_excludes_all_12_official_zero_trade_days":True,
        "consecutive_zero_execution_report_rows_max":longest,
        "longest_zero_execution_first_report_date":longest_first,
        "longest_zero_execution_last_report_date":longest_last,
        "illustrative_June20_T_is_NOT_red2x_strategy_event":True,
        "illustrative_June20_next_valid_stock_bar":"2008-07-07",
        "official_zero_execution_report_rows_between_consecutive_valid_bars":len(inter),
        "illustrative_forward_reported_source_day_horizons":official_h,
        "illustrative_forward_valid_stock_K_horizons":valid_h,
        "no_prices_imputed_or_trades_fabricated":True,
        "actual_official_exchange_session_calendar_and_tradeable_status_verified":False,
        "every_historical_stock_day_broker_order_fill_verified":False,
        "full_market_PIT_member_day_universe_verified":False,
        "true_aftercost_strategy_pnl_verified":False,
        "finmind_free_source_PRIVATE_NONCOMMERCIAL_ONLY":True,
        "zero_new_market_api_or_provider_requests":True,
        "ledger_sha256":hash_bytes(ledger),
        "ledger_bytes":len(ledger),
    }
    return {
        "6149_original_official_june_july_zero_execution_vs_valid_bar.csv":ledger,
        "manifest.json":canon(m),
        "quality_gate.json":canon({"status":"STOP_REVIEW_REQUIRED",
                                   "errors":[],"full_market_backtest":False,
                                   "actual_fillability_verified":False,
                                   "source_prices_not_imputed":True}),
    }


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--private-price-zip",type=Path,required=True)
    p.add_argument("--original-official-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    x=p.parse_args()
    o=compute(x.private_price_zip.read_bytes(),x.original_official_zip.read_bytes())
    if x.verify:
        for name,data in o.items():
            f=x.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=data:
                raise ValueError("Independent source replay differs at "+name)
    else:
        x.out.mkdir(parents=True,exist_ok=False)
        for name,data in o.items():(x.out/name).write_bytes(data)
    m=json.loads(o["manifest.json"])
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED",
        "official_report_rows":m["source_official_quote_day_rows"],
        "source_valid_executed_price_rows":m["official_positive_execution_quote_rows"],
        "source_zero_execution_no_price_rows":m["official_zero_execution_no_price_rows"],
        "zero_streak":m["consecutive_zero_execution_report_rows_max"],
        "source_illustrative_valid_nextK":m["illustrative_June20_next_valid_stock_bar"],
        "verified_exact_bytes":x.verify,
    },sort_keys=True))


if __name__=="__main__":
    main()
