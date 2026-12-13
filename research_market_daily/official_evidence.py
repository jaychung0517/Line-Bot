"""Verify dated exchange publications and archived issuer/action evidence."""
import argparse
import base64
import csv
import io
import json
import os
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from .audit import LAST, calendar_days, canonical, checked_zip, digest, official_rows, require, source_date
from .run import Drive, Local

ROOT = Path(__file__).parent
NUMBER = r"\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2}"
TWSE = "https://www.twse.com.tw/"


def annual(item):
    year = int(item["period"])
    require(item["url"] == f"{TWSE}downloads/zh/about/company/factbook/{year+1}/2.03.html", "Unexpected annual source")
    require(f"# Daily TAIEX in {year}" in item["text"], "Wrong annual table title")
    cells = {}
    for line in item["text"].splitlines():
        match = re.match(r"^L\d+:\s*(\d{1,2})\s*\|(.*)$", line)
        if not match:
            continue
        day = int(match[1])
        values = [part.strip() for part in match[2].split("|")
                  if re.fullmatch(r"-|" + NUMBER, part.strip())]
        require(len(values) == 12 and day not in cells, "Incomplete or duplicated annual row")
        cells[day] = values
    require(cells.keys() == set(range(1,32)), "Annual close grid is incomplete")
    return {date(year, month, day).isoformat(): Decimal(value.replace(",",""))
            for day, prices in cells.items() for month, value in enumerate(prices,1) if value != "-"}


def monthly(item):
    url, kind = item["url"], item["kind"]
    family = "MI_5MINS_HIST" if kind == "ohlc" else "FMTQIK"
    require(url.startswith(TWSE) and family in url and "2026" in url, "Unexpected monthly source")
    text = item["text"]
    marker = "最高指數" if kind == "ohlc" else "成交筆數"
    require(marker in text, "Missing monthly headings")
    results = {}
    for line in text.splitlines():
        match = re.match(r"^(?:L\d+:\s*)?(115/\d{2}/\d{2})\s*\|(.*)$", line)
        if match:
            d = source_date(match[1])
            cells = [s.strip().replace(",","") for s in match[2].split("|")]
            require(d.startswith(item["period"]+"-") and d not in results, "Wrong or duplicate month row")
            o, h, l, c = map(Decimal, cells[:4])
            if kind == "ohlc":
                require(min(o,h,l,c)>0 and h>=max(o,l,c) and l<=min(o,h,c),"Invalid official OHLC")
                results[d] = (o,h,l,c)
            else:
                close = Decimal(cells[3])
                require(min(o,h,l,close)>0 and all(v==v.to_integral_value() for v in (o,h,l)),"Invalid daily transactions")
                results[d] = close
    require(results,"No monthly observations")
    return results


def csv_rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def table(path, header, rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def manifest_file(z, manifest, path, sha_name):
    raw = z[path]
    require(digest(raw)==manifest[sha_name], "Source member SHA mismatch")
    return raw


def issuer_movement(item):
    year, kind = int(item["period"]), item["kind"]
    page = {"listing":"1.06","delisting":"1.07"}[kind]
    title = r"New Listings(?: for Stock)?" if kind=="listing" else "Delistings"
    require(item["url"]==f"{TWSE}downloads/zh/about/company/factbook/{year+1}/{page}.html"
            and re.search(f"# {title} in {year}",item["text"])
            and "Copyright" in item["text"],"Wrong or incomplete issuer event publication")
    for line in item["text"].splitlines():
        m = re.match(r"^L\d+:\s*(\d{4})\s*\|\s*([^|]+).*\|\s*(\d{1,2})/(\d{1,2})\s*$",line)
        if m:
            yield [m[1],kind,date(year,int(m[3]),int(m[4])).isoformat(),m[2].strip(),item["url"],
                   digest(item["text"].encode())]


def verify_previous_study(prior):
    lines = prior["SHA256SUMS"].decode().splitlines()
    for line in lines:
        sha, name = line.split(maxsplit=1)
        require(digest(prior[name])==sha,"Prior study manifest SHA mismatch")
    return len(lines)


def ledger(state, expected, issuer_tables, selected, gaps, prior, dividend, out, archives=None):
    prior_members = verify_previous_study(prior)
    s = base64.b64decode(state["calendar_raw"],validate=True)
    require(digest(s)==state["calendar_source_sha256"],"Frozen calendar member checksum mismatch")
    cfg = json.loads((ROOT/"sources.json").read_bytes())
    require(state["inventory_sha256"]==digest(canonical(cfg)),"Wrong frozen inventory")
    days = set(calendar_days(s,cfg["calendar"]["dates_sha256"]))
    require(len(days)==state["calendar_count"] and days==state["market"].keys(),"Market/TradingDate replay mismatch")
    require(state["processed"]==[x["name"] for x in cfg["batches"]],"Incomplete source inventory")
    close, bar, trades, provenance = {}, {}, {}, []
    publication_periods = {}
    for item in expected:
        period, kind = item["period"],item["kind"]
        values = annual(item) if kind=="annual" else monthly(item)
        wanted = {d for d in days if d.startswith(period)}
        require(values.keys()==wanted,"Official date set mismatch for "+period+" "+kind+": "+str(sorted(set(values)^wanted)))
        key = kind,period
        require(key not in publication_periods,"Duplicate source period")
        publication_periods[key] = len(values)
        target = {"annual":close,"ohlc":bar,"session":trades}[kind]
        require(not target.keys() & values.keys(),"Overlapping official table")
        target.update(values)
        provenance.append([kind,period,item["url"],digest(item["text"].encode()),len(values)])
    original_bars = {k:tuple(Decimal(str(i)) for i in v) for k,v in state["official"]["price"].items() if k in days}
    original_trade = {k:Decimal(str(v)) for k,v in state["official"]["sessions"].items() if k in days}
    require(not (bar.keys() & original_bars.keys()) and not (trades.keys() & original_trade.keys()),"Monthly source duplicates sealed originals")
    bar.update(original_bars)
    trades.update(original_trade)
    original_dual = original_bars.keys() & original_trade.keys()
    for name, members in sorted((archives or {}).items()):
        match = re.fullmatch(r"TW-V13-MarketOfficial-(\d{4}-\d{2})(?:-v\d+)?\.zip",name)
        if not match:
            continue
        m = json.loads(members["manifest.json"])
        period = match[1]
        require(m["month"]==period and m["publisher"]=="TWSE" and m["index_kind"]=="TAIEX_PRICE" and
                bool(m["permission_reference"].strip()),"Official raw provenance incomplete")
        raw_sets = {}
        for k,target in (("price",bar),("sessions",trades)):
            src = m[k]
            family = "MI_5MINS_HIST" if k=="price" else "FMTQIK"
            require(src["url"].startswith(TWSE) and family in src["url"],"Unexpected original source URL")
            raw = manifest_file(members,src,src["member"],"sha256")
            parsed = {d:(tuple(Decimal(str(i)) for i in x) if k=="price" else Decimal(str(x)))
                      for d,x in official_rows(raw,k).items() if d<=LAST}
            wanted = {d for d in days if d.startswith(period+"-")}
            require(parsed.keys()==wanted and wanted and src["through"]>=max(wanted),"Official original dates mismatch")
            require(all(d not in target or target[d]==x for d,x in parsed.items()),"Conflict in official source archive")
            target.update(parsed)
            raw_sets[k]=parsed.keys()
            provenance.append([k+"_original",period,src["url"],digest(raw),len(parsed)])
        original_dual |= raw_sets["price"] & raw_sets["sessions"]
    observed = close.keys() | trades.keys()
    table(out/"official_publications.csv",["type","period","url","publication_text_sha256","sessions"],provenance)
    def diff(a,b):
        return abs(Decimal(str(a))-Decimal(str(b))) > Decimal("0.02")
    close_result, dual, gaps_days, comparisons = set(),set(),[],[]
    mismatches = Counter()
    for d in sorted(days):
        market = state["market"][d]
        sources = {v for v in (close.get(d),trades.get(d),bar[d][-1] if d in bar else None) if v is not None}
        price_ok = bool(sources) and all(not diff(c,market["close"]) for c in sources) and len(sources)==1
        if sources and not price_ok:
            mismatches["close"] += 1
        if price_ok and d in observed:
            close_result.add(d)
        ohlc_ok = d in bar and market["ohlc"] is not None and not any(diff(a,b) for a,b in zip(market["ohlc"],bar[d],strict=True))
        if d in bar and not ohlc_ok:
            mismatches["ohlc"] += 1
        if ohlc_ok and d in trades and price_ok:
            dual.add(d)
        if d not in dual:
            gaps_days.append([d,d in observed,d in close_result,d in bar,d in trades,ohlc_ok])
        comparisons.append([d,market["close"],close.get(d),trades.get(d),bar[d][-1] if d in bar else None,price_ok,ohlc_ok,d in dual])
    table(out/"market_verified_days.csv",["date","candidate_close","annual_close","transaction_close","daily_close","close_matches","ohlc_matches","verified_two_daily_tables"],comparisons)
    table(out/"missing_daily_evidence.csv",["date","calendar_and_close_publication","close_matches","ohlc_table","transaction_table","ohlc_matches"],gaps_days)
    identity = csv_rows(prior["work/results/247_dated_review.csv"])
    gap_rows = csv_rows(gaps["missing_sessions_between_observations.csv"])
    known = csv_rows(gaps["zero_rows_70_dated_evidence.csv"])
    require(len(identity)==len({r["code"] for r in identity})==247,"247 archive census mismatch")
    table(out/"historical_issuer_review.csv",["code","dated_evidence","references","historical_interval_verified","ordinary_share_pit_verified"],
          ([r[k] for k in ("code","dated_evidence_note","dated_evidence_references","historical_listing_interval_verified","historical_ordinary_share_pit_verified")] for r in identity))
    events = sorted({tuple(row) for item in issuer_tables for row in issuer_movement(item)})
    require(len({(r[0],r[1],r[2]) for r in events})==len(events),"Conflicting issuer movements")
    zero_codes = {r["code"] for r in identity}
    table(out/"twse_dated_movements.csv",["code","event","date","issuer_name","source","publication_text_sha256","is_2020_22_zero_source"],
          ((*r,r[0] in zero_codes) for r in events))
    gap_keys = {(r["code"],r["first_session_without_row"],r["next_raw"]):r for r in gap_rows}
    matched = []
    for e in selected:
        key = e["code"],e["halt"],e["resume"]
        gap = gap_keys[key]
        trading_days = sorted(d for d in days if e["halt"]<=d<e["resume"])
        require(trading_days[-1]==gap["last_session_without_row"] and
                len(trading_days)==int(gap["sessions"]),"Gap differs from published no-trade sessions")
        matched.append([*key,e["category"],e["ratio"],e["cash_per_old_share"],len(trading_days),e["quality"],e["source"]])
    table(out/"documented_gap_matches.csv",
          ["code","stop","resume","category","share_ratio","cash_per_old_share","matched_sessions","source_status","source"],
          matched)
    actions_manifest = json.loads(dividend["manifest.json"])
    name = "ogd31612_original_listed_dividend_decisions.json"
    raw = manifest_file(dividend,actions_manifest,name,"original_sha256")
    decisions = json.loads(raw)
    return {"market_sessions":len(days),"official_calendar_observed":len(observed),
            "official_close_calendar_matched":len(close_result),"strict_dual_daily_matched":len(dual),
            "official_ohlc_observed":len(bar),"official_dual_originals_matched":len(dual & original_dual),"price_disagreements":dict(mismatches),
            "market_source_replies":len(state["market"]),"stock_source_replies":sum(map(len,state["stocks"].values())),
            "stock_source_windows":{k:len(v) for k,v in state["stocks"].items()},
            "zero_history_prior_candidates":len(known),"zero_2020_2022_candidates":len(identity),
            "twse_dated_movements":len(events),"issuer_movements_for_zero_codes":len({r[0] for r in events if r[0] in zero_codes}),
            "gap_matches_reviewed":len(matched),"gap_sessions_reviewed":sum(r[6] for r in matched),"prior_study_members_verified":prior_members,
            "known_issuer_episodes":sum(bool(r["dated_evidence_note"]) for r in identity),
            "verified_individual_pit":sum(r["historical_ordinary_share_pit_verified"].lower()=="true" for r in identity),
            "stock_gap_intervals":len(gap_rows),"stock_gaps_market_source_reply_count":len(state["market"]),
            "raw_stock_rows":sum(r["rows"] for q in state["stocks"].values() for r in q.values()),
            "unpriced_rows":sum(r["unpriced"] for q in state["stocks"].values() for r in q.values()),
            "dividend_board_decisions":len(decisions),"dividend_sha256":digest(raw),
            "pit_denominator_certified":False,"corporate_action_entitlements_certified":False,
            "acceptance":"REVIEW_REQUIRED","strategy_approval_required":True}


def replay_publication_hashes(state, plan, out):
    """Reproduce exact official price/date matches when OAuth cannot see owner uploads."""
    data = state["market"]
    raw_calendar = base64.b64decode(state["calendar_raw"],validate=True)
    require(digest(raw_calendar)==state["calendar_source_sha256"],"Calendar SHA mismatch")
    dates_sha = json.loads((ROOT/"sources.json").read_bytes())["calendar"]["dates_sha256"]
    require(set(calendar_days(raw_calendar,dates_sha))==data.keys(),"Frozen date set differs from prices")
    for src in state["official_sources"].values():
        require(digest(base64.b64decode(src["raw"],validate=True))==src["sha256"],"Original official SHA mismatch")
    checked = {"annual": set(), "session": set(), "ohlc": set()}
    results = []
    for item in plan["published_values"]:
        kind, period = item["kind"],item["period"]
        days = {d for d in data if d.startswith(period)}
        if kind == "ohlc":
            values = {d:[format(Decimal(str(v)),".2f") for v in data[d]["ohlc"]] for d in days}
        else:
            values = {d:format(Decimal(str(data[d]["close"])),".2f") for d in days}
        exact = len(days)==item["rows"] and digest(canonical(values))==item["official_values_sha256"]
        if exact:
            checked[kind].update(days)
        results.append([kind,period,item["rows"],exact,item["url"],item["publication_text_sha256"],
                        item["official_values_sha256"]])
    table(out/"publication_hash_replay.csv",
          ["kind","period","sessions","exact_match","url","publication_text_sha256","official_values_sha256"],results)
    originals = set(state["official"]["price"]) & set(state["official"]["sessions"]) & data.keys()
    return {"mode":"PUBLISHED_VALUE_HASH_REPLAY","market_sessions":len(data),
            "official_close_calendar_exact":len(checked["annual"] | checked["session"] | originals),
            "official_daily_dual_exact":len((checked["ohlc"] & checked["session"]) | originals),
            "official_ohlc_exact":len(checked["ohlc"] | originals),
            "original_daily_pairs":len(originals),
            "unmatched_periods":[[r[0],r[1]] for r in results if not r[3]],
            "market_source_replies":len(data),
            "stock_source_windows":{k:len(v) for k,v in state["stocks"].items()},
            "pit_and_corporate_evidence_location":"private owner-uploaded input; locally audited",
            "finmind_new_data_requests":0,"acceptance":"REVIEW_REQUIRED","strategy_approval_required":True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    plan = json.loads((ROOT/"official_evidence_inputs.json").read_bytes())
    store = Local(args.local) if args.local else Drive()
    def obtain(label):
        item = plan[label]
        raw = store.get(item["name"])
        require(raw is not None and digest(raw)==item["sha256"],"Missing or changed Drive input: "+item["name"])
        return checked_zip(raw)
    sealed = obtain("checkpoint")
    out = args.output
    out.mkdir(parents=True,exist_ok=False)
    if plan["package"]["name"] not in store.objects:
        require(not args.local,"Private evidence package is missing")
        report = replay_publication_hashes(json.loads(sealed["state.json"]),plan,out)
    else:
        inputs = obtain("package")
        names = [name for name in store.objects if re.fullmatch(r"TW-V13-MarketOfficial-\d{4}-\d{2}(?:-v\d+)?\.zip",name)]
        archives = {name:checked_zip(store.get(name)) for name in names}
        report = ledger(json.loads(sealed["state.json"]),json.loads(inputs["public_tables.json"]),
                        json.loads(inputs["issuer_tables.json"]),json.loads(inputs["selected_events.json"]),
                        checked_zip(inputs["gaps.zip"]),checked_zip(inputs["prior247.zip"]),
                        checked_zip(inputs["dividend.zip"]),out,archives)
    (out/"quality.json").write_bytes(canonical(report))
    (out/"input_manifest.json").write_bytes(canonical(plan))
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if not args.local:
        run = os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
        store.save(out,f"TW-V13-OfficialEvidence-{run}.zip",run)


if __name__=="__main__":
    main()
