"""Original 8053 fixed volume signals -> actual TPEx six dated anomaly evidence.

No new market HTTP. Only SHA-pinned private original 8053 FinMind Free
NONCOMMERCIAL stock source (#13937221202) and six original TPEx quote/status
sample responses (#13955731382). EXPOST source observability audit only; no
trade, returns, predictions, excluded historical signals, or imputed prices.
"""
from __future__ import annotations
import argparse,csv,hashlib,io,json,zipfile
from collections import Counter
from pathlib import Path
from research_backtest.tpex_8053_six_unpriced_original_source_probe import (
    PRICE_SHA, CODE, SAMPLES, MONTHS, DAYS, parse_quote, parse_status, canon,
)

OFFICIAL_SHA="636e2d776bc216b2e26ae8ba2c38aa23215e1052a7f00af14df6a7d9211d376a"
HORIZONS=(1,3,5,10)
FIELDS=(
    "stock_id","original_signal_T_date","horizon_subsequent_VALID_K_not_exchange_sessions",
    "original_future_VALID_stock_K_date","right_censored_future_K",
    "raw_zero_volume_omitted_rows_crossed","raw_positive_reported_volume_zero_OHLC_rows_crossed",
    "any_unpriced_original_RAW_crossed","official_sample_confirmed_periodic_dated_crossings",
    "official_sample_confirmed_periodic_crossing_count",
    "official_sample_is_NOT_guaranteed_execution_restriction_for_all_stock_days",
    "future_quality_flag_is_EXPOST_not_Tclose_signal",
    "issuer_PIT_session_eligibility_and_real_order_fill_verified",
)
STATE="8053_IMMUTABLE_ORIGINAL_194_EVENTS_FOUR_HORIZONS_AND_SIX_CONFIRMED_TPEX_SAMPLE_LINK"

def sha(b):return hashlib.sha256(b).hexdigest()

def unzip(b,expected):
    if sha(b)!=expected:raise ValueError("Pinned original private ZIP source SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if z.testzip() is not None or len(z.namelist())!=len(set(z.namelist())):
            raise ValueError("Original source ZIP CRC or duplicate entries invalid")
        return {n:z.read(n) for n in z.namelist()}

def inner(data,metadata):
    k=metadata["path"]
    b=data.get(k)
    if b is None or sha(b)!=metadata["sha256"] or len(b)!=metadata["bytes"]:
        raise ValueError("Original private provider inner source SHA or size changed")
    return b

def original_events(price_zip):
    z=unzip(price_zip,PRICE_SHA)
    manifest=json.loads(z["manifest.json"])
    quality=manifest["quality"]
    q=[r for r in quality if r["stock_id"]==CODE]
    if len(quality)!=16 or len(q)!=1 or manifest["summary"]["red_2x_signal_days_after_500_bars"]!=2232:
        raise ValueError("Original private source frozen population incorrect")
    q=q[0]
    raw=json.loads(inner(z,q["provider_source"]))
    norm=list(csv.DictReader(io.StringIO(inner(z,q["normalized_price"]).decode())))
    event=list(csv.DictReader(io.StringIO(inner(z,q["derived_events"]).decode())))
    if (len(raw),len(norm),len(event))!=(1971,1873,194):
        raise ValueError("Original 8053 raw/validK/events denominators changed")
    srcidx={r["date"]:i for i,r in enumerate(raw)}
    kidx={r["date"]:i for i,r in enumerate(norm)}
    if len(srcidx)!=1971 or len(kidx)!=1873 or any(x["date"] not in kidx or x["stock_id"]!=CODE for x in event):
        raise ValueError("Original source duplicated dates or altered event T dates")
    for d,vol,money in SAMPLES:
        r=raw[srcidx[d]]
        if (float(r["Trading_Volume"])!=vol or float(r["Trading_money"])!=money or
            any(float(r[k])!=0 for k in ("open","max","min","close")) or d in kidx):
            raise ValueError("Original six source anomaly volumes or missing OHLC changed")
    zero=sum(float(r["Trading_Volume"])==0 and float(r["open"])==0 for r in raw)
    pos=sum(float(r["Trading_Volume"])>0 and float(r["Trading_money"])>0 and
            all(float(r[k])==0 for k in ("open","max","min","close")) for r in raw)
    if (zero,pos)!=(79,19):
        raise ValueError("Original all-8053 unpriced source anomaly count changed")
    return raw,norm,event,srcidx,kidx

def approved_official_samples(official_zip):
    z=unzip(official_zip,OFFICIAL_SHA)
    expected={"manifest.json","quality_gate.json","independent_qa.json"} | {
        f"original_public_tpex/response_{i:02d}.json" for i in range(1,12)}
    if set(z)!=expected:raise ValueError("Official 8053 archived source files changed")
    m=json.loads(z["manifest.json"])
    if (m["requests_performed"]!=11 or m.get("public_source_blocked") is not False or
        m.get("private_original_finmind_16_source_sha256")!=PRICE_SHA):
        raise ValueError("Original official source request state or provenance changed")
    statuses={};quotes={}
    for i,r in enumerate(m["original_public_tpex_response_audit"],1):
        k=f"original_public_tpex/response_{i:02d}.json"
        if (r["source_file"]!=k or r["http"]!=200 or
            sha(z[k])!=r["sha256"] or len(z[k])!=r["bytes"]):
            raise ValueError("Original TPEx source response bytes or URL missing")
        if r["kind"]=="status":
            if r["requested"] not in DAYS:raise ValueError("Unauthorized TPEx historic date")
            original=parse_status(z[k],r["requested"])
            if original!=r["parsed"] or original["classification"]!="OFFICIAL_PERIODIC_AUCTION_ON_DATE":
                raise ValueError("Six original TPEx date-specific confirmed 8053 periodic rows changed")
            row=original["matches"][0]
            if row["name"]!="巨擘":raise ValueError("Official 8053 issuer printed name changed")
            statuses[r["requested"].replace("/","-")]=row
        elif r["kind"]=="quote":
            if r["requested"] not in MONTHS:raise ValueError("Unauthorized historic TPEx stock month")
            original=parse_quote(z[k],r["requested"])
            if original!=r["parsed"] or original["classification"]!="OFFICIAL_STOCK_MONTH_QUOTE_ROWS_FOUND":
                raise ValueError("Original official code 8053 monthly evidence incomplete")
            for quote in original["quote"]:
                if (quote["official_open"] is not None or quote["official_close"] is not None
                    or quote["reported_name"]!="巨擘"):
                    raise ValueError("Official sample unexpectedly has real executable price, review manually")
                quotes[quote["day"]]=quote
        else:raise ValueError("Unexpected prior official source action")
    sampledates={x[0] for x in SAMPLES}
    if set(statuses)!=sampledates or set(quotes)!=sampledates:
        raise ValueError("One of six original official issuer/day quote or status source rows missing")
    if [quotes[x[0]]["official_thousand_shares"] for x in SAMPLES]!=[0,1,1,0,1,0]:
        raise ValueError("Previous actual official thousand-share 8053 reported volumes changed")
    for day,row in statuses.items():
        if str(row["changed"]).strip() not in ("Y","Ｙ") or str(row["periodic"]).strip() not in ("Y","Ｙ"):
            raise ValueError("Original 8053 changed/periodic flags not validated")
        if day < "2016-01-01" and row["batch_minutes"] not in ("030","30"):
            raise ValueError("Earlier official interval unexpectedly not 30min")
    return statuses,quotes

def calculate(price_zip,official_zip):
    raw,bars,events,rawidx,kidx=original_events(price_zip)
    validstatuses,official_quotes=approved_official_samples(official_zip)
    sampledates=set(validstatuses)
    ledger=[];stats={h:Counter() for h in HORIZONS}
    source_samples_event_days=set()
    h5_occurrences=0
    for e in events:
        day=e["date"]
        for h in HORIZONS:
            i=kidx[day]
            ct=stats[h];ct["original_denominator"]+=1
            if i+h>=len(bars):
                ct["right_censored"]+=1
                row={"stock_id":CODE,"original_signal_T_date":day,
                    "horizon_subsequent_VALID_K_not_exchange_sessions":h,
                    "original_future_VALID_stock_K_date":None,"right_censored_future_K":True,
                    "raw_zero_volume_omitted_rows_crossed":None,
                    "raw_positive_reported_volume_zero_OHLC_rows_crossed":None,
                    "any_unpriced_original_RAW_crossed":None,
                    "official_sample_confirmed_periodic_dated_crossings":None,
                    "official_sample_confirmed_periodic_crossing_count":None,
                }
            else:
                ct["complete"]+=1
                nextday=bars[i+h]["date"]
                segment=raw[rawidx[day]+1:rawidx[nextday]]
                zero=0;pos=0;hits=[]
                for obs in segment:
                    v=float(obs["Trading_Volume"])
                    if obs["date"] in sampledates:
                        hits.append(obs["date"])
                    if v==0 and all(float(obs[x])==0 for x in ("open","max","min","close")):
                        zero+=1
                    elif v>0 and float(obs["Trading_money"])>0 and all(
                            float(obs[x])==0 for x in ("open","max","min","close")):
                        pos+=1
                    elif not(v>0 and all(float(obs[x])>0 for x in ("open","max","min","close"))):
                        raise ValueError("Original private source unexpectedly contains unclassified raw price")
                if hits and pos==0:
                    raise ValueError("Official confirmed 8053 dates not traced to original positive-volume/no-OHLC RAW")
                if zero+pos:ct["any_unpriced_event_paths"]+=1
                if zero:ct["zero_volume_unpriced_event_paths"]+=1
                if pos:ct["positive_volume_unpriced_event_paths"]+=1
                if hits:
                    ct["sample_confirmed_event_paths"]+=1
                    ct["sample_confirmed_anomaly_crossings"]+=len(hits)
                    if h==5:
                        source_samples_event_days.add(day);h5_occurrences+=len(hits)
                row={"stock_id":CODE,"original_signal_T_date":day,
                    "horizon_subsequent_VALID_K_not_exchange_sessions":h,
                    "original_future_VALID_stock_K_date":nextday,"right_censored_future_K":False,
                    "raw_zero_volume_omitted_rows_crossed":zero,
                    "raw_positive_reported_volume_zero_OHLC_rows_crossed":pos,
                    "any_unpriced_original_RAW_crossed":(zero+pos)>0,
                    "official_sample_confirmed_periodic_dated_crossings":"|".join(sorted(hits)),
                    "official_sample_confirmed_periodic_crossing_count":len(hits),
                }
            row.update({
                "official_sample_is_NOT_guaranteed_execution_restriction_for_all_stock_days":True,
                "future_quality_flag_is_EXPOST_not_Tclose_signal":True,
                "issuer_PIT_session_eligibility_and_real_order_fill_verified":False,
            })
            ledger.append(row)
    h5=stats[5]
    if (h5["original_denominator"],h5["complete"],h5["right_censored"],
        h5["any_unpriced_event_paths"],h5["zero_volume_unpriced_event_paths"],
        h5["positive_volume_unpriced_event_paths"],
        h5["sample_confirmed_event_paths"],h5["sample_confirmed_anomaly_crossings"]) != (
            194,192,2,41,34,14,7,8):
        raise ValueError("Original 8053 194 T+5 source event / six official sample crosswalk count changed")
    if len(source_samples_event_days)!=7 or h5_occurrences!=8:
        raise ValueError("Frozen official date sample did not affect exactly 7 source signals")
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=FIELDS,lineterminator="\n",extrasaction="raise")
    writer.writeheader();writer.writerows(ledger)
    derived=buf.getvalue().encode()
    manifest={
        "schema_version":1,"state":STATE,
        "source_original_16_private_price_zip_sha256":PRICE_SHA,
        "source_original_8053_six_official_sample_zip_sha256":OFFICIAL_SHA,
        "frozen_16_code_original_source_events_untouched":2232,
        "frozen_8053_original_event_count_untouched":194,
        "four_horizon_original_8053_signal_status_rows":len(ledger),
        "original_8053_tplus5_total_unpriced_event_paths":41,
        "original_8053_tplus5_event_paths_crossing_six_official_8053_periodic_sample_days":7,
        "six_original_official_8053_periodic_sample_days_crossing_count":8,
        "original_8053_tplus5_event_paths_not_covered_by_six_official_date_samples":34,
        "original_8053_tplus5_event_T_dates_for_six_official_samples":sorted(source_samples_event_days),
        "horizon_replays":{str(h):dict(stats[h]) for h in HORIZONS},
        "every_official_sample_had_NO_official_quoted_OHLC_despite_reported_volume":True,
        "official_thousand_share_volume_rounded_zero_does_not_prove_no_actual_shares":True,
        "no_new_market_data_source_calls":True,
        "source_original_provider_FINMIND_PRIVATE_NONCOMMERCIAL_ONLY":True,
        "all_future_crossings_EXPOST_quality_warnings_not_Tclose_features":True,
        "actual_historical_order_fillability_all_8053_days_verified":False,
        "official_status_of_remaining_34_affected_event_paths_verified":False,
        "historical_8053_issuer_day_PIT_membership_venue_actions_verified":False,
        "full_TWSE_TPEx_2006_2025_population_adjusted_OOS_profitability_verified":False,
        "csv_sha256":sha(derived),"csv_bytes":len(derived),
    }
    return {
        "8053_frozen_194_events_4H_official_6_sample_source_paths.csv":derived,
        "manifest.json":canon(manifest),
        "quality_gate.json":canon({"status":"STOP_REVIEW_REQUIRED","errors":[],
            "no_tclose_future_status_leak":True,
            "no_retrospective_signal_or_return_filtered":True,
            "not_full_market_or_executable_backtest":True,
        }),
    }

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--original-16-price-zip",required=True,type=Path)
    a.add_argument("--8053-official-sample-zip",required=True,type=Path)
    a.add_argument("--out",required=True,type=Path)
    a.add_argument("--verify",action="store_true")
    x=a.parse_args()
    result=calculate(x.original_16_price_zip.read_bytes(),x.__dict__["8053_official_sample_zip"].read_bytes())
    if x.verify:
        for name,contents in result.items():
            f=x.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=contents:
                raise ValueError("Two-job independent original source/signal case ledger differs byte-exact: "+name)
    else:
        x.out.mkdir(parents=True,exist_ok=False)
        for name,contents in result.items():(x.out/name).write_bytes(contents)
    m=json.loads(result["manifest.json"])
    print(json.dumps({"status":"STOP_REVIEW_REQUIRED",
        "original_8053_signal_count":m["frozen_8053_original_event_count_untouched"],
        "original_Tplus5_source_anomaly_paths":m["original_8053_tplus5_total_unpriced_event_paths"],
        "official_six_sample_proven_periodic_crossing_signal_count":
            m["original_8053_tplus5_event_paths_crossing_six_official_8053_periodic_sample_days"],
        "remaining_unsampled_affected_source_signals":
            m["original_8053_tplus5_event_paths_not_covered_by_six_official_date_samples"],
        "verified":x.verify},sort_keys=True,ensure_ascii=False))

if __name__=="__main__":main()
