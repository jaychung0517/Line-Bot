"""Run bounded, independent V1.3 evidence queues. FinMind requests: zero."""
import argparse
import csv
import io
import json
import os
import re
import tempfile
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from .audit import canonical, checked_zip, digest, official_rows, source_date
from .run import Drive, Local
from . import continuous_price_review as price_review
from . import continuous_corporate_import as corporate_import

TRACKS = ("pit", "corporate_actions", "price_quality", "market_ohlc")
START, END = "2016-01-01", "2026-11-13"
CHECKPOINT = ("TW-V13-MarketDaily-v2-46233740768-1-61.zip",
              "32312bda783951d9f112b0169a59fff87f10d55dacfc8a5328c56ef3ebc27c30")
STREAMS = {
    "pit": [("twse_delisting", "https://openapi.twse.com.tw/v1/company/suspendListingCsvAndHtml", "11543"),
            ("twse_new_listing", "https://openapi.twse.com.tw/v1/company/newlisting", "11542")],
    "corporate_actions": [("twse_ex_dividend_preview", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", "89748")],
    "price_quality": [
        ("twse_halt", "https://www.twse.com.tw/exchangeReport/TWTAWU?response=open_data", "11677"),
        ("tpex_halt", "https://www.tpex.org.tw/web/stock/aftertrading/spendi/sprc_result.php?l=zh-tw&o=data", "48665"),
    ],
    "market_ohlc": [],
}
COOLDOWN = 23 * 3600
MAX_BYTES = 8 * 1024 * 1024
STARTED = "started"
FAILED = "failed"


def now():
    return datetime.now(timezone.utc).isoformat()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        raise HTTPError(request.full_url, code, "Redirect not followed", headers, fp)


def official_get(url):
    request = Request(url, headers={"User-Agent":"TWVolume-Research-OGD/1.0", "Accept":"application/json,text/csv,*/*"})
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        raw = response.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Official payload was empty or exceeds the fixed byte limit")
    return raw


class Journal:
    """An Issue journal survives Drive credentials, cancelled runners and new workflow attempts."""
    def __init__(self, repo, token, run):
        self.base = f"https://api.github.com/repos/{repo}/issues/181/comments"
        self.token, self.run = token, run

    def call(self, url, body=None, method=None):
        headers = {"Authorization":f"Bearer {self.token}", "Accept":"application/vnd.github+json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        with urlopen(Request(url, data=canonical(body) if body is not None else None, headers=headers, method=method), timeout=25) as response:
            return None if response.status == 204 else json.load(response)

    def read(self):
        records = []
        for page in range(1, 100):
            batch = self.call(f"{self.base}?per_page=100&page={page}")
            for comment in batch:
                if comment.get("user", {}).get("login") != "github-actions[bot]":
                    continue
                match = re.search(r"<!-- v13-data-qa (\{[^\n]+\}) -->", comment.get("body", ""))
                if match:
                    records.append(json.loads(match[1]))
            if len(batch) < 100:
                return records
        raise RuntimeError("Evidence journal exceeded configured scan limit")

    def failure(self, record):
        safe = {"run":self.run, **record}
        if any(x["id"] == safe["id"] for x in self.read()):
            return
        payload = json.dumps(safe,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c").replace(">",r"\u003e")
        label = "停止" if safe["stop"] else "待確認"
        body = (f"V1.3 驗收 {label}｜{safe['track']}｜{safe['root']}\n\n"
                f"嘗試 `{safe['id']}`，時間 {safe['at']}。{safe['error']}\n\n"
                f"目前同根因 {safe['count']} 次。{safe['next']}\n\n"
                f"[Actions #{self.run}](https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{self.run})\n\n"
                f"<!-- v13-data-qa {payload} -->")
        self.call(self.base, {"body":body})


class LocalJournal:
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True,exist_ok=True)

    def read(self):
        return [json.loads(f.read_bytes()) for f in sorted(self.folder.glob("*.json"))]

    def failure(self, record):
        target = self.folder / (digest(record["id"].encode()) + ".json")
        if not target.exists():
            target.write_bytes(canonical(record))


def initial(track):
    return {"track":track,"revision":0,"sources":{},"inputs":{},"known":{},"failures":[]}


def reopen(store, track):
    pattern = rf"TW-V13-QA2-{track}-(\d+)-[\w-]+\.zip"
    candidates = [(int(m[1]),n) for n in store.objects if (m:=re.fullmatch(pattern,n))]
    if not candidates:
        return initial(track)
    rev, name = max(candidates)
    if sum(r == rev for r,_ in candidates) != 1:
        raise ValueError("Conflicting checkpoint revision")
    state = json.loads(checked_zip(store.get(name))["state.json"])
    if state["track"] != track or state["revision"] != rev:
        raise ValueError("Invalid checkpoint identity")
    return state


def persist(store, state, run, receipt, raw=None):
    updated = {**state,"revision":state["revision"] + 1}
    name = f"TW-V13-QA2-{state['track']}-{updated['revision']:06d}-{run}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path/"state.json").write_bytes(canonical(updated))
        (path/"receipt.json").write_bytes(canonical(receipt))
        if raw is not None:
            (path/"source.bin").write_bytes(raw)
        store.save(path,name,run)
    state["revision"] = updated["revision"]
    return name


def code(row, *keys):
    v = pick(row,*keys)
    if not re.fullmatch(r"[0-9A-Z]{4,7}",v):
        raise ValueError("Unexpected stock code in official payload")
    return v


def pick(row, *keys):
    for key in keys:
        if key in row:
            return str(row[key] or "").strip()
    raise KeyError("Missing official fields: "+", ".join(keys))


def day(value):
    if not value or re.fullmatch(r"[0－-]+",value):
        return ""
    value = value.replace("年","/").replace("月","/").removesuffix("日")
    if re.fullmatch(r"\d{2,4}[./-]\d{1,2}[./-]\d{1,2}",value):
        y,m,d = map(int,re.split(r"[./-]",value))
        return date(y+1911 if y<1911 else y,m,d).isoformat()
    return source_date(value)


def api_rows(raw, source):
    if source == "tpex_halt":
        from research_backtest.tpex_ogd_halt_history import parse_csv
        return parse_csv(raw)["rows"]
    if source == "twse_halt":
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeError:
            body = raw.decode("cp950")
        fields = {"證券代號","暫停交易日期","暫停交易時間","恢復交易日期","恢復交易時間"}
        lines = [[cell.strip() for cell in line] for line in csv.reader(io.StringIO(body))]
        start = next((i for i,line in enumerate(lines) if fields <= set(line)),None)
        if start is None:
            raise ValueError("TWSE open data CSV is missing the published halt and resumption headers")
        headers = lines[start]
        result = []
        for line in lines[start+1:]:
            if not any(line) or line[0].startswith(("註","說明")):
                continue
            if len(line) != len(headers):
                raise ValueError("TWSE halt CSV data row has unexpected column count")
            result.append(dict(zip(headers,line,strict=True)))
        return result
    rows = json.loads(raw)
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        raise ValueError("Official JSON did not contain a row array")
    return rows


def matches(source, raw, seed):
    rows = api_rows(raw,source)
    output = {}
    for row in rows:
        if source == "twse_delisting":
            c = code(row,"Code","上市編號")
            d = day(pick(row,"DelistingDate","終止上市日期"))
            if START <= d <= END and (c in seed["universe"] or c in seed["priority"]):
                ident = f"TWSE|delist|{c}|{d}"
                output[ident] = {"code":c,"date":d,"priority":c in seed["priority"],"status":"dated_event"}
        elif source == "twse_new_listing":
            c = code(row,"Code","股票代號")
            observed = day(pick(row,"ListingDate","上市日期"))
            approved = day(pick(row,"ApprovedListingDate","核准上市日期"))
            kind, d = ("listing",observed) if observed else ("listing_notice",approved)
            if START <= d <= END and (c in seed["universe"] or c in seed["priority"]):
                ident = f"TWSE|{kind}|{c}|{d}"
                output[ident] = {"code":c,"date":d,"company":pick(row,"Company","公司名稱"),
                                 "notice":pick(row,"Note","備註"),"priority":c in seed["priority"],
                                 "status":"dated_event" if observed else "approved_listing_notice"}
        elif source == "twse_ex_dividend_preview":
            c = code(row,"Code","StockNo","股票代號","代號")
            d = day(pick(row,"ExRightsDate","Date","除權息日期","除權除息日期"))
            if START <= d <= END and c in seed["corporate_codes"]:
                output[f"TWSE|preview|{c}|{d}"] = {"code":c,"date":d,"status":"preview_only",
                                 "cash_preview":pick(row,"CashDividend","現金股利"),
                                 "stock_ratio_preview":pick(row,"StockDividendRatio","無償配股率")}
        else:
            if source == "tpex_halt":
                c, first, resume = row["code"], row["halt_date_observed"], row["resume_date_observed"]
                a, b = row["halt_time_uninterpreted"], row["resume_time_uninterpreted"]
            else:
                c = code(row,"Code","StockNo","證券代號")
                first = day(pick(row,"SuspensionDate","SuspendDate","暫停交易日期"))
                resume = day(pick(row,"ResumptionDate","ResumeDate","恢復交易日期"))
                a = pick(row,"SuspensionTime","SuspendTime","暫停交易時間")
                b = pick(row,"ResumptionTime","ResumeTime","恢復交易時間")
            key = f"{c}|{first}|{resume}"
            if key in seed["gaps"]:
                full = (a.replace(":","") in ("0900","090000") and b.replace(":","") in ("0900","090000")
                        and c in seed["ordinary_pit_verified"])
                output[key] = {"code":c,"halt":first,"resume":resume,"halt_time":a,"resume_time":b,
                               "status":"verified_full_gap" if full else "dated_gap_match"}
    return output


def market_batch(source, raw, seed, candidate, existing):
    month = source.removeprefix("market-")
    rows = official_rows(raw,"price")
    expected = {d for d in candidate if d.startswith(month+"-")}
    if set(rows) != expected or not rows:
        raise ValueError("TWSE monthly CSV does not cover the exact checkpoint calendar month")
    if any(not candidate[d]["ohlc"] for d in expected):
        raise ValueError("Frozen candidate is missing OHLC for the supplied month")
    def points(values):
        return tuple(Decimal(str(v)).quantize(Decimal(".01")) for v in values)
    return {d:{"status":"verified_ohlc" if points(row)==points(candidate[d]["ohlc"]) else "ohlc_discrepancy",
               "official":[str(v) for v in points(row)],"candidate":[str(v) for v in points(candidate[d]["ohlc"])]}
            for d,row in rows.items() if d not in seed["verified_market_days"] and d not in existing}


def frozen_checkpoint(store):
    raw = store.get(CHECKPOINT[0])
    if raw is None or digest(raw) != CHECKPOINT[1]:
        raise ValueError("Frozen market state missing or SHA256 mismatch")
    data = json.loads(checked_zip(raw)["state.json"])
    rows = data["market"]
    if len(rows) != 2646 or max(rows) != END:
        raise ValueError("Frozen market state does not have the expected date coverage")
    return data


def candidate_market(store):
    return frozen_checkpoint(store)["market"]


def inputs_for_months(store, seed, handled):
    verified_months = set(seed["verified_months"])
    pattern = r"TW-V13-(?:MarketOfficial|TAIEX-PriceOriginal)-(20\d{2}-\d{2})-v\d+\.zip"
    return [(name,m[1]) for name in sorted(store.objects) if (m:=re.fullmatch(pattern,name))
            and "2016-01"<=m[1]<="2026-11" and m[1] not in verified_months and name not in handled]


def read_month(store, name, month):
    members = checked_zip(store.get(name))
    m = json.loads(members["manifest.json"])
    if (m["month"],m["publisher"],m["index_kind"]) != (month,"TWSE","TAIEX_PRICE") or not m["permission_reference"].strip():
        raise ValueError("Unauthorized or invalid TWSE monthly input metadata")
    src = m["price"]
    pattern = r"https://www\.twse\.com\.tw/indicesReport/MI_5MINS_HIST(?:\?date=\d{8}&response=csv)?"
    if not re.fullmatch(pattern,src["url"]):
        raise ValueError("Unexpected TWSE price-index source URI")
    raw = members[src["member"]]
    if digest(raw) != src["sha256"]:
        raise ValueError("TWSE input member SHA mismatch")
    return raw, src["url"]


def stopped(records, track, source):
    return any(r["track"]==track and r["source"]==source and r["stop"] for r in records)


def note_failure(journal, old, track, source, attempt, exc):
    if isinstance(exc,HTTPError):
        root = f"http_{exc.code}"
        immediate = exc.code in (401,403,429) or 300<=exc.code<400
        alternative = ("來源要求驗證、限流或拒絕存取。已停止此來源自動請求，需確認授權或正式替代端點。"
                       if immediate else "查核相同官方端點的服務狀態或使用已授權原件。")
    else:
        root = ("network" if isinstance(exc,(TimeoutError,URLError)) else
                "drive_or_auth" if source == "drive_checkpoint" else "schema_or_integrity")
        immediate = source == "drive_checkpoint" and any(x in str(exc).lower() for x in
                    ("invalid_grant","missing env","403","not found","permission"))
        alternative = ("需確認既有 OAuth 授權或 Drive 可見範圍。其他未受阻工作可獨立執行。"
                       if source == "drive_checkpoint" else "保留錯誤，確認官方欄位、SHA 或網路狀態後再處理。")
    history = [r for r in old if (r["track"],r["source"],r["root"]) == (track,source,root)]
    record = {"id":attempt,"track":track,"source":source,"root":root,"at":now(),
              "error":str(exc).replace("\n"," ")[:550],"count":len(history)+1,
              "previous":[{"id":r["id"],"at":r["at"],"run":r.get("run")} for r in history],
              "stop":immediate or len(history)>=1,"needs_attention":immediate,"next":alternative}
    journal.failure(record)
    old.append(record)
    return record


def pending(track, seed, store, state, old, feeds=None):
    if stopped(old,track,"drive_checkpoint"):
        return []
    if track == "market_ohlc":
        tasks = [(f"market-{month}",name,"TWSE-authorized-export")
                 for name,month in inputs_for_months(store,seed,state["inputs"])]
    else:
        tasks = list(STREAMS[track] if feeds is None else feeds)
        if track == "corporate_actions":
            tasks += corporate_import.packages(store,state["inputs"])
        if track == "price_quality" and feeds is None:
            tasks += [(f"frozen-stock-{item['run']}",item["name"],"original-research-archive")
                      for item in price_review.items() if item["name"] not in state["inputs"]]
    def ready(task):
        source,_,_ = task
        if stopped(old,track,source):
            return False
        prior = state["sources"].get(source)
        # These endpoints are snapshots for a closed historical study. Do not re-fetch a
        # successfully archived snapshot until an independent source revision is approved.
        if prior and source in {x[0] for x in STREAMS[track]}:
            return feeds is not None and (datetime.now(timezone.utc)-datetime.fromisoformat(prior)).total_seconds()>=COOLDOWN
        failures = [r for r in old if (r["track"],r["source"]) == (track,source)]
        if source=="twse_halt" and len(failures)==1 and "Missing official fields: SuspensionDate" in failures[0]["error"]:
            return True
        if failures and (datetime.now(timezone.utc)-datetime.fromisoformat(max(r["at"] for r in failures))).total_seconds()<COOLDOWN:
            return False
        return True
    return [task for task in tasks if ready(task)]


def process(track, seed, store, journal, run, limit, get=official_get, feeds=None, local=False):
    state = reopen(store,track)
    old = journal.read()
    output = {"track":track,"run":run,"status":"WAITING_INPUT","new_evidence":0,"new_accepted":0,
              "approved_baseline":seed["baseline"][track],"batches":[],"errors":[],"finmind_requests":0}
    state.setdefault("source_digests",{})
    known_before = set(state["known"])
    baseline = set(seed["seen"][track])
    tasks = pending(track,seed,store,state,old,feeds)
    candidate = candidate_market(store) if track == "market_ohlc" and tasks else None
    stock_items = {item["name"]:item for item in price_review.items()} if track == "price_quality" else {}
    frozen = None
    requests = 0
    backlog = 0
    state.setdefault("classifications",{})
    for source, target, license_ref in tasks:
        key = source
        if requests >= limit:
            backlog += 1
            continue
        requests += 1
        attempt = f"{run}-{track}-{requests}"
        raw = None
        classification = None
        try:
            if track == "market_ohlc":
                raw, url = read_month(store,target,source.removeprefix("market-"))
                found = market_batch(source,raw,seed,candidate,state["known"])
            elif source.startswith("frozen-stock-"):
                if frozen is None:
                    frozen = frozen_checkpoint(store)
                classification, raw = price_review.review_archive(store,stock_items[target],frozen)
                url, found = target, {}
            elif license_ref == "authorized-exchange-export":
                kind, year = source.rsplit("-",1)
                raw,url = corporate_import.read_corporate(store,target,kind,year)
                found = corporate_import.results(raw,kind,year,set(seed["universe"]))
            else:
                raw = get(target)
                url = target
                found = matches(source,raw,seed)
        except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
            err = note_failure(journal,old,track,key,attempt,exc)
            output["errors"].append(err)
            if raw is not None:
                err["backup"] = persist(store,state,run,{**err,"source":url,"source_sha256":digest(raw)},raw)
            continue
        source_sha = digest(raw)
        added = {k:{**v,"source":url,"sha256":source_sha} for k,v in found.items()
                 if k not in state["known"] and k not in baseline}
        state["known"].update(added)
        state["sources"][key] = now()
        previous_sha = state["source_digests"].get(key)
        state["source_digests"][key] = source_sha
        if track == "market_ohlc" or license_ref in ("original-research-archive","authorized-exchange-export"):
            state["inputs"][target] = source_sha
        if classification:
            state["classifications"][target] = classification
        receipt = {"at":now(),"id":attempt,"run":run,"source":url,"license_reference":license_ref,
                   "source_sha256":source_sha,"raw_reused":previous_sha == source_sha,"observed":len(found),"new_evidence":len(added),
                   "new_accepted":sum(v["status"].startswith("verified_") for v in added.values())}
        if classification:
            receipt.update(classification,classification_sha256=source_sha,source_sha256=classification["original_sha256"])
        receipt["backup"] = persist(store,state,run,receipt,None if previous_sha == source_sha else raw)
        output["batches"].append(receipt)
        output["new_evidence"] += receipt["new_evidence"]
        output["new_accepted"] += receipt["new_accepted"]
        if not local and key in {row[0] for row in STREAMS[track]}:
            time.sleep(3)
    if track == "price_quality":
        from collections import Counter
        totals = Counter()
        for rec in state["classifications"].values():
            totals.update(rec["reason_counts"])
        count = sum(totals.values())
        if count > price_review.TOTAL_FLAGGED:
            raise ValueError("Classification exceeds the sealed queue size")
        output["classification"] = {"new_classified":sum(r.get("new_classified",0) for r in output["batches"]),
                                    "classified":count,"remaining":price_review.TOTAL_FLAGGED-count,
                                    "batches_completed":len(state["classifications"]),"batch_count":len(stock_items),
                                    "reason_counts":dict(totals)}
    cumulative = sum(v["status"].startswith("verified_") for v in state["known"].values())
    output.update(revision=state["revision"],backlog=backlog,cumulative_new_evidence=len(state["known"]),
                  cumulative_new_accepted=cumulative,zero_duplicate_check=known_before.issubset(state["known"]),
                  stopped_paths=sorted({r["source"] for r in old if r["track"]==track and r["stop"]}))
    if output["batches"]:
        output["status"] = "PROCESSED_WITH_ERRORS" if output["errors"] else "PROCESSED"
    elif output["errors"] or output["stopped_paths"]:
        output["status"] = "PARTIAL_OR_STOPPED"
    elif tasks:
        output["status"] = "WAITING_FOR_REFRESH"
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--track",choices=TRACKS)
    p.add_argument("--plan",action="store_true")
    p.add_argument("--seed",type=Path,default=Path(__file__).with_name("continuous_qa_seed.json"))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--local",type=Path)
    args = p.parse_args()
    seed = json.loads(args.seed.read_bytes())
    run = os.environ.get("GITHUB_RUN_ID","local")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    journal = LocalJournal(args.local/"journal") if args.local else Journal(os.environ["GITHUB_REPOSITORY"],os.environ["GH_TOKEN"],run.split("-")[0])
    old = journal.read()
    if args.plan:
        result = []
        if not stopped(old,"planner","drive_checkpoint"):
            try:
                store = Local(args.local) if args.local else Drive()
            except Exception as exc:
                note_failure(journal,old,"planner","drive_checkpoint",f"{run}-plan-storage",exc)
                raise
            for track in TRACKS:
                try:
                    if pending(track,seed,store,reopen(store,track),old):
                        result.append(track)
                except Exception as exc:
                    if not stopped(old,track,"drive_checkpoint"):
                        note_failure(journal,old,track,"drive_checkpoint",f"{run}-{track}-plan",exc)
        args.output.write_bytes(canonical(result))
        print(json.dumps(result))
        return
    if not args.track:
        p.error("--track is required unless planning")
    if stopped(old,args.track,"drive_checkpoint"):
        result = {"track":args.track,"run":run,"status":"STOPPED","source":"drive_checkpoint",
                  "stopped_paths":["drive_checkpoint"],"new_evidence":0,"new_accepted":0}
    else:
        try:
            store = Local(args.local) if args.local else Drive()
            result = process(args.track,seed,store,journal,run,10 if args.track=="price_quality" else 4,local=bool(args.local))
        except Exception as exc:
            f = note_failure(journal,journal.read(),args.track,"drive_checkpoint",f"{run}-{args.track}-storage",exc)
            result = {"track":args.track,"run":run,"status":"STOPPED" if f["stop"] else "ERROR",
                      "errors":[f],"new_evidence":0,"new_accepted":0}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(canonical(result))
    print(json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    main()
