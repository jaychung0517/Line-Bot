"""Bounded private-source audit of OFFICIAL TPEx historical 6149 data.

Exactly one historic code, six individual-stock months and six requested market
status dates. No bulk market download or licensed provider API. Source page must
disclose the status action or no status endpoint is guessed.
"""
from __future__ import annotations
import argparse,hashlib,json,re,time,urllib.error,urllib.parse,urllib.request
from pathlib import Path

HOST="www.tpex.org.tw"
SOURCE_PAGE=f"https://{HOST}/zh-tw/mainboard/trading/info/altered.html"
QUOTE_ACTION="afterTrading/tradingStock"
MONTHS=("2007/10/01","2007/11/01","2008/06/01","2008/07/01","2008/08/01","2008/09/01")
DAYS=("2008/09/08","2008/09/09","2008/09/10","2008/09/11","2008/09/12","2008/09/15")
BUDGET=13
MAX_BYTES=1500000
UNCERTIFIED=("actual_6149_2008_09_11_stop_day_verified",
             "no_missing_official_quote_means_suspension",
             "p_it_6149_legal_issuer_and_share_class_verified",
             "full_twse_tpex_issuer_day_universe_verified",
             "realistic_short_hold_trade_fills_verified",
             "price_gaps_are_capital_actions_adjusted")

def sha(b): return hashlib.sha256(b).hexdigest()
def canon(a):return (json.dumps(a,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()

def endpoint(action,day=None,path=None):
    if action=="page":
        if day is not None or path is not None:raise ValueError("No page arguments")
        return SOURCE_PAGE
    if action=="month":
        if day not in MONTHS or path is not None:raise ValueError("Unregistered month")
        values={"code":"6149","date":day,"response":"json"}
        suffix=QUOTE_ACTION
    elif action=="status":
        if day not in DAYS or not path or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*/[A-Za-z0-9_-]{2,80}",path):
            raise ValueError("Unregistered date or unverified official action")
        values={"date":day,"response":"json"}
        suffix=path
    else:raise ValueError("Unregistered source category")
    return f"https://{HOST}/www/zh-tw/{suffix}?"+urllib.parse.urlencode(values)

def official_action(body):
    txt=body.decode("utf8",errors="replace")
    candidates=set(re.findall(r'tables\.init\s*\(\s*\{.{0,1300}?\baction\s*:\s*[\'"]([A-Za-z0-9_/-]+)[\'"]',txt,re.S))
    if len(candidates)!=1:return None
    a=next(iter(candidates))
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*/[A-Za-z0-9_-]{2,80}",a):return None
    if not any(w in a.lower() for w in ("alter","suspend","change","special")):return None
    return a

def summarize(body):
    try: data=json.loads(body)
    except (ValueError,UnicodeError):return {"state":"NON_JSON_UNCONFIRMED","hits":[]}
    if not isinstance(data,dict) or not isinstance(data.get("tables"),list):
        return {"state":"UNRECOGNIZED_JSON_UNCONFIRMED","hits":[]}
    tables=[];hits=[]
    for i,t in enumerate(data["tables"][:12]):
        if not isinstance(t,dict):continue
        rows=t.get("data",[])
        if not isinstance(rows,list):rows=[]
        title=str(t.get("title",""))[:120]
        tables.append({"index":i,"title":title,"rows":len(rows)})
        for row in rows:
            values=row if isinstance(row,list) else list(row.values()) if isinstance(row,dict) else []
            if any(re.search(r"(?<!\d)6149(?!\d)",str(v)) for v in values):
                hits.append({"table_index":i,"title":title,"values":[str(v)[:110] for v in values[:30]]})
    return {"state":"FOUND_6149" if hits else "NO_6149_ROW_UNCONFIRMED",
            "hits":hits[:25],"tables":tables,"stat":str(data.get("stat",""))[:80]}

def http_once(u, getter=None):
    p=urllib.parse.urlsplit(u)
    if p.scheme!="https" or p.netloc!=HOST or not p.path.startswith(("/zh-tw/mainboard/trading/info/","/www/zh-tw/")):
        raise ValueError("Official HTTPS allowlist violation")
    if getter:return getter(u)
    req=urllib.request.Request(u,headers={"Accept":"application/json,text/html;q=0.8",
        "User-Agent":"PersonalNoncommercialResearchAudit/1.0"})
    with urllib.request.urlopen(req,timeout=18) as r:
        if urllib.parse.urlsplit(r.geturl()).hostname!=HOST:
            raise ValueError("Cross-host redirect forbidden")
        body=r.read(MAX_BYTES+1)
        return r.status,body

def collect(out,*,getter=None,sleep=time.sleep):
    out.mkdir(parents=True,exist_ok=False)
    logs=[];blocked=False
    def attempt(kind,req_url):
        nonlocal blocked
        if blocked or len(logs)>=BUDGET:return None
        row={"kind":kind,"url":req_url,"http":None,"state":"NOT_CONFIRMED",
             "source":None,"sha256":None,"bytes":None,"extracted":None}
        try:
            status,body=http_once(req_url,getter)
            if len(body)>MAX_BYTES:raise ValueError("Official body over fixed limit")
            row["http"]=status
            if status in (403,429):row["state"]="BLOCKED_STOP_ALL";blocked=True
            elif status!=200:row["state"]="HTTP_NON_200"
            else:
                filename=f"official_original/response_{len(logs)+1:02d}.bin"
                f=out/filename;f.parent.mkdir(parents=True,exist_ok=True)
                f.write_bytes(body)
                row.update(state="SOURCE_BYTES_CAPTURED",source=filename,sha256=sha(body),bytes=len(body))
                if kind!="official_status_page":row["extracted"]=summarize(body)
        except urllib.error.HTTPError as exc:
            row["http"]=exc.code
            row["state"]="BLOCKED_STOP_ALL" if exc.code in (403,429) else "HTTP_ERROR"
            if exc.code in (403,429):blocked=True
        except (urllib.error.URLError,TimeoutError,ValueError,OSError) as exc:
            row.update(state="SOURCE_UNAVAILABLE",error_type=type(exc).__name__)
        logs.append(row)
        return row
    p=attempt("official_status_page",endpoint("page"))
    action=official_action((out/p["source"]).read_bytes()) if p and p["source"] else None
    for month in MONTHS:
        if blocked:break
        attempt(f"monthly_code_6149_{month}",endpoint("month",month))
        sleep(1.5)
    if action and not blocked:
        for day in DAYS:
            if blocked:break
            attempt(f"altered_status_{day}",endpoint("status",day,action))
            sleep(1.5)
    result={"schema_version":1,"state":"OFFICIAL_6149_BOUNDED_SOURCE_PROVENANCE_ONLY",
            "stock_code":"6149","fixed_status_dates":list(DAYS),"fixed_quote_months":list(MONTHS),
            "requested":len(logs),"budget":BUDGET,"blocked":blocked,
            "discovered_actual_status_action":action,
            "observed_6149_status_rows":sum(len((x.get("extracted") or {}).get("hits",[])) for x in logs if x["kind"].startswith("altered_status_")),
            "originals":logs,"source_allowlist":[SOURCE_PAGE,QUOTE_ACTION],
            "no_provider_api_or_bulk_download":True,
            "results_do_not_prove_source_not_covered_when_empty":True,
            **{x:False for x in UNCERTIFIED}}
    (out/"manifest.json").write_bytes(canon(result))
    (out/"quality_gate.json").write_bytes(canon({
        "status":"STOP_SOURCE_BLOCKED" if blocked else "STOP_REVIEW_REQUIRED",
        "actual_suspension_start_verified":False,"errors":[],
        "market_session_status_proven":False}))
    return result

def verify(out):
    x=json.loads((out/"manifest.json").read_bytes())
    errors=[]
    if x["requested"]!=len(x["originals"]) or x["requested"]>BUDGET:
        errors.append("Original bounded request ledger inconsistent")
    for row in x["originals"]:
        if row["source"]:
            f=out/row["source"]
            if f.is_symlink() or not f.is_file() or len(f.read_bytes())!=row["bytes"] or sha(f.read_bytes())!=row["sha256"]:
                errors.append("Original public TPEx response bytes mutated")
            elif row["kind"]!="official_status_page" and row["extracted"]!=summarize(f.read_bytes()):
                errors.append("Public TPEx original parsed classification differs")
    if any(x.get(k) is not False for k in UNCERTIFIED):
        errors.append("Unverified suspension or PIT inference")
    gate=json.loads((out/"quality_gate.json").read_bytes())
    if gate.get("actual_suspension_start_verified") is not False:
        errors.append("Unverified actual 6149 suspension claimed")
    result={"status":"STOP_ERROR" if errors else gate["status"],"errors":errors,
            "official_response_bytes_replayed":not errors,"exact_6149_stop_day_verified":False}
    (out/"independent_qa.json").write_bytes(canon(result))
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        x=verify(a.out);print(json.dumps(x,sort_keys=True,ensure_ascii=False))
        return 2 if x["status"]=="STOP_ERROR" else 0
    x=collect(a.out)
    print(json.dumps({"requests":x["requested"],"blocked":x["blocked"],
       "status_action":x["discovered_actual_status_action"],
       "6149_official_status_hit_rows":x["observed_6149_status_rows"]},sort_keys=True))
    return 0

if __name__=="__main__":raise SystemExit(main())
