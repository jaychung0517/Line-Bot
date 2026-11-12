"""One-code, 6 fixed-day TPEx altered-trading official followup.

Original official page action, form and 6 individual-stock monthly response
bytes all pinned to successful earlier private run #43224742439. No guessed
endpoint, paid data, provider evasion or full-market web scrape.
"""
from __future__ import annotations
import argparse,hashlib,io,json,re,time,urllib.parse,urllib.error,urllib.request,zipfile
from pathlib import Path
from research_backtest.tpex_6149_official_status_probe import canon,sha,summarize

SOURCE_ZIP_SHA="5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd"
SOURCE_PAGE_SHA="24a65e07053399e41da44b2606652e36d97da6c6ef85a109d62f76703d595b9f"
SOURCE_RUN=43224742439
CODE="6149"
DATES=("2008/09/08","2008/09/09","2008/09/10","2008/09/11","2008/09/12","2008/09/15")
ACTION="afterTrading/chtm"
HOST="www.tpex.org.tw"
MAX_BODY=1500000
BLOCKED=("exact_6149_halt_effective_day_verified","no_6149_row_proves_suspension",
         "legal_issuer_PIT_ordinary_share_universe_verified",
         "historical_6149_cash_adjustment_verified","executable_Tplus1_trade_PnL_verified")
PARENT_UNVERIFIED=("actual_6149_2008_09_11_stop_day_verified",
  "no_missing_official_quote_means_suspension",
  "p_it_6149_legal_issuer_and_share_class_verified",
  "full_twse_tpex_issuer_day_universe_verified",
  "realistic_short_hold_trade_fills_verified",
  "price_gaps_are_capital_actions_adjusted")

def pinned_source(zipped):
    if sha(zipped)!=SOURCE_ZIP_SHA:raise ValueError("Pinned original TPEx artifact ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or set(names)!=set(
            ["manifest.json","quality_gate.json","independent_qa.json"]+
            [f"official_original/response_{j:02d}.bin" for j in range(1,8)]):
            raise ValueError("Pinned source ZIP members changed")
        if z.testzip() is not None:raise ValueError("Original official archive CRC failure")
        raw={n:z.read(n) for n in names}
    manifest=json.loads(raw["manifest.json"])
    rows=manifest["originals"]
    if (manifest["requested"]!=7 or len(rows)!=7
        or manifest["blocked"] is not False or any(manifest.get(k) is not False for k in PARENT_UNVERIFIED)
        or sha(raw["official_original/response_01.bin"])!=SOURCE_PAGE_SHA):
        raise ValueError("Original official source manifest/state invalid")
    page=raw["official_original/response_01.bin"].decode("utf-8",errors="replace")
    if (not re.search(r'tables\.init\s*\(\s*\{.{0,1300}?\baction\s*:\s*["\']afterTrading/chtm["\']',page,re.S)
        or 'name="date"' not in page or 'data-start="20080409"' not in page):
        raise ValueError("Status API action and date form NOT actually present in pinned OFFICIAL HTML")
    original_months={}
    for i,record in enumerate(rows,1):
        name=f"official_original/response_{i:02d}.bin"
        if (record["source"]!=name or record["http"]!=200
            or sha(raw[name])!=record["sha256"] or len(raw[name])!=record["bytes"]):
            raise ValueError("Original monthly official bytes or sha changed")
        if i==1:continue
        obj=json.loads(raw[name])
        if obj.get("code")!=CODE or obj.get("stat")!="ok" or not isinstance(obj.get("tables"),list):
            raise ValueError("Original per-code official identity/shape not accepted")
        day=record["kind"].removeprefix("monthly_code_6149_")
        data=obj["tables"][0]["data"]
        if not isinstance(data,list) or any(not isinstance(r,list) or len(r)<7 for r in data):
            raise ValueError("Original official daily row schema unexpected")
        obs=[]
        for row in data:
            # Documented official table: date, 成交仟股, 成交仟元, 開高低收 ...
            raw_vol=str(row[1]).replace(",","")
            vol=int(raw_vol) if raw_vol.isdigit() else None
            obs.append({"roc_day":row[0],"volume_1000_shares":vol,
                        "raw_open":row[3],"raw_close":row[6],
                        "no_transaction_quote":vol==0 and row[3]=="--" and row[6]=="--"})
        original_months[day]={"source_sha256":record["sha256"],"issuer_printed_name":obj.get("name"),
                              "official_rows":len(obs),
                              "no_transaction_price_dash_rows":sum(r["no_transaction_quote"] for r in obs),
                              "first":obs[0] if obs else None,
                              "last":obs[-1] if obs else None,
                              "all_days":obs}
    sep=original_months.get("2008/09/01")
    if not sep or sep["official_rows"]!=8 or sep["last"]["roc_day"]!="97/09/10" or sep["last"]["raw_close"]!="1.84":
        raise ValueError("Expected official 2008 Sept last observed quote not reproduced")
    return original_months

def status_url(day):
    if day not in DATES:raise ValueError("Nonregistered daily probe")
    return "https://"+HOST+"/www/zh-tw/"+ACTION+"?"+urllib.parse.urlencode({"date":day,"response":"json"})

def fetch(u,getter=None):
    parsed=urllib.parse.urlsplit(u)
    if parsed.scheme!="https" or parsed.netloc!=HOST or parsed.path!="/www/zh-tw/"+ACTION:
        raise ValueError("TPEx URL allowlist rejected source")
    if getter:return getter(u)
    req=urllib.request.Request(u,headers={"Accept":"application/json",
        "User-Agent":"PrivateNoncommercialSourceAudit/1.0"})
    with urllib.request.urlopen(req,timeout=20) as r:
        if urllib.parse.urlsplit(r.geturl()).hostname!=HOST:raise ValueError("Cross-host redirect refused")
        return r.status,r.read(MAX_BODY+1)

def collect(source_zip,out,*,getter=None,sleep=time.sleep):
    months=pinned_source(source_zip)  # ONLY proven official HTML action used
    out.mkdir(parents=True,exist_ok=False)
    logs=[];blocked=False
    for day in DATES:
        if blocked:break
        u=status_url(day)
        row={"day":day,"url":u,"http":None,"state":"NOT_CONFIRMED",
             "source":None,"sha256":None,"bytes":None,"parsed":None}
        try:
            http,body=fetch(u,getter)
            row["http"]=http
            if len(body)>MAX_BODY:raise ValueError("Unexpected oversized source")
            if http in (403,429):row["state"]="BLOCKED_STOP_ALL";blocked=True
            elif http!=200:row["state"]="HTTP_NON_200"
            else:
                name=f"private_official/status_{day.replace('/','_')}.json"
                f=out/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(body)
                row.update(state="SOURCE_PRESERVED",source=name,sha256=sha(body),
                           bytes=len(body),parsed=summarize(body))
        except urllib.error.HTTPError as exc:
            row["http"]=exc.code;row["state"]="BLOCKED_STOP_ALL" if exc.code in (403,429) else "HTTP_ERROR"
            if exc.code in (403,429):blocked=True
        except (OSError,TimeoutError,urllib.error.URLError,ValueError) as exc:
            row.update(state="SOURCE_UNAVAILABLE",error_type=type(exc).__name__)
        logs.append(row)
        sleep(1.5)
    result={"schema_version":1,"state":"6149_OFFICIAL_2008_DATED_TPEX_ALTERED_STATUS_PROVENANCE",
            "original_official_source_zip_sha256":SOURCE_ZIP_SHA,
            "official_page_sha256":SOURCE_PAGE_SHA,
            "verified_official_status_action":ACTION,
            "original_6149_months":months,
            "fixed_days_requested":list(DATES),"performed":len(logs),"blocked":blocked,
            "public_official_daily_requests_only":True,"zero_provider_or_bulk_calls":True,
            "status_entries":logs,
            "with_6149_status_row":sum(len((r.get("parsed") or {}).get("hits",[])) for r in logs),
            "2008_09_11_actual_halt_not_inferred_from_missing_quote":True,
            **{x:False for x in BLOCKED}}
    (out/"manifest.json").write_bytes(canon(result))
    (out/"quality_gate.json").write_bytes(canon({"status":"STOP_SOURCE_BLOCKED" if blocked else "STOP_REVIEW_REQUIRED",
        "errors":[],"actual_halt_effective_day_verified":False,"full_market_backtest_valid":False}))
    return result

def verify(source_zip,out):
    pinned_source(source_zip)
    m=json.loads((out/"manifest.json").read_bytes())
    errors=[]
    if m["performed"]!=len(m["status_entries"]) or m["performed"]>len(DATES):
        errors.append("Request count unbounded")
    for row in m["status_entries"]:
        if row["day"] not in DATES or row["url"]!=status_url(row["day"]):
            errors.append("Unexpected official source URL")
        if row["source"]:
            f=out/row["source"]
            if f.is_symlink() or not f.is_file() or sha(f.read_bytes())!=row["sha256"] or len(f.read_bytes())!=row["bytes"]:
                errors.append("Original official source changed")
            elif summarize(f.read_bytes())!=row["parsed"]:
                errors.append("Original official status parsing changed")
    if any(m.get(x) is not False for x in BLOCKED):
        errors.append("Unverified effective halt date or issuer-day asserted")
    gate=json.loads((out/"quality_gate.json").read_bytes())
    if gate.get("actual_halt_effective_day_verified") is not False:
        errors.append("Unsupported halt assertion")
    outcome={"status":"STOP_ERROR" if errors else gate["status"],
             "errors":errors,"source_bytes_replayed":not errors,
             "exact_6149_halt_date_verified":False}
    (out/"independent_qa.json").write_bytes(canon(outcome))
    return outcome

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    source=args.source_zip.read_bytes()
    if args.verify:
        out=verify(source,args.out)
        print(json.dumps(out,sort_keys=True,ensure_ascii=False))
        return 2 if out["status"]=="STOP_ERROR" else 0
    r=collect(source,args.out)
    print(json.dumps({"queries":r["performed"],"6149_status_table_rows":r["with_6149_status_row"],
           "blocked":r["blocked"],"2008_09_official_quotes":r["original_6149_months"]["2008/09/01"]["official_rows"],
           "source_html_action":r["verified_official_status_action"]},sort_keys=True))
    return 0

if __name__=="__main__":raise SystemExit(main())
