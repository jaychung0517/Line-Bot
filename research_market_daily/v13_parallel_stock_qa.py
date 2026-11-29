"""Build independent, source-backed V1.3 stock review queues without market requests."""
import argparse
import base64
import csv
import io
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research_market_daily.audit import calendar_days, canonical, checked_zip, digest, require, source_date
from research_market_daily.official_evidence import issuer_movement, manifest_file, table, verify_previous_study

CHECKPOINT_SHA = "32312bda783951d9f112b0169a59fff87f10d55dacfc8a5328c56ef3ebc27c30"
EVIDENCE_SHA = "35b56dcc50e9e3e6be60744e18f11c4d5c72235805abb6ccd1ae09ecb44b1ee0"
MARKET_QA_SHA = "52bbcfe7e471d9d65e8c71df66eba395bb40379531f9f15b557fdf54a4786b21"
WINDOW_START = "2016-01-01"
WINDOW_END = "2026-11-13"


def archive(path, sha):
    raw = path.read_bytes()
    require(digest(raw) == sha, f"Pinned archive changed: {path.name}")
    return checked_zip(raw)


def rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def pit(inputs, state, out):
    prior = checked_zip(inputs["prior247.zip"])
    verify_previous_study(prior)
    cases = rows(prior["work/results/247_dated_review.csv"])
    events = defaultdict(set)
    for item in json.loads(inputs["issuer_tables.json"]):
        for code, event, day, name, url, _ in issuer_movement(item):
            events[code].add((event, day, name, url))
    gaps = checked_zip(inputs["gaps.zip"])
    terminated = rows(gaps["dated_termination_review.csv"])
    term = defaultdict(list)
    for row in terminated:
        term[row["code"]].append(row)
    codes = set(state["stocks"]["2020-22"])
    require(len(cases) == len({x["code"] for x in cases}) == 247
            and all(x["code"] in codes and not state["stocks"]["2020-22"][x["code"]]["rows"] for x in cases),
            "247 PIT queue disagrees with source census")
    lead_counts = Counter()
    queue = []
    for case in cases:
        code = case["code"]
        labels = []
        observed = sorted(events.get(code, ()))
        before = [x for x in term.get(code, []) if x["official_termination_date"] < WINDOW_START]
        if before:
            labels.append("termination_before_scope")
        if case["known_instrument_episode_type"]:
            labels.append("instrument_episode_hint")
        if observed:
            labels.append("dated_twse_event")
        if len({e[2] for e in observed}) > 1:
            labels.append("multiple_names_check_reuse_or_rename")
        if not labels and case["dated_evidence_note"]:
            labels.append("other_archived_dated_lead")
        lead_counts.update(labels or ["no_categorized_dated_lead"])
        queue.append([code, state["stocks"]["2020-22"][code]["raw_sha256"],
                      "|".join(labels), json.dumps(observed,ensure_ascii=False),
                      json.dumps(before,ensure_ascii=False), case["dated_evidence_references"],
                      "NEEDS_HISTORICAL_IDENTITY_AND_INTERVAL"])
    table(out/"pit_queue.csv",["code","raw_source_sha256","evidence_flags","twse_events","older_terminations",
                              "prior_sources","status"],queue)
    return {"candidate_codes":len(queue),"codes_with_twse_dated_event":lead_counts["dated_twse_event"],
            "evidence_flags":dict(lead_counts),"certified_intervals":0,"full_universe_denominator_verified":False}


def optional_source_day(value):
    if value in ("", "0", "-"):
        return ""
    require(re.fullmatch(r"\d{7}", value), "Unexpected dividend proposal date format")
    return source_date(value)


def actions(inputs, state, out):
    dividend = checked_zip(inputs["dividend.zip"])
    manifest = json.loads(dividend["manifest.json"])
    raw = manifest_file(dividend,manifest,"ogd31612_original_listed_dividend_decisions.json","original_sha256")
    require(len(raw) == manifest["original_bytes"], "Dividend original size mismatch")
    review = []
    keys = set()
    stages = Counter()
    for row in json.loads(raw):
        code = row["公司代號"]
        require(re.fullmatch(r"[0-9A-Z]{4,7}",code), "Unexpected dividend issuer code")
        stages[row["決議（擬議）進度"]] += 1
        key = [row[k] for k in ("公司代號","股利年度","股利所屬年(季)度","股利所屬期間","期別","決議（擬議）進度")]
        require(tuple(key) not in keys, "Duplicate source decision key")
        keys.add(tuple(key))
        snapshot = optional_source_day(row["出表日期"])
        board = optional_source_day(row["董事會（擬議）股利分派日"])
        meeting = optional_source_day(row["股東會日期"])
        review.append([*key,snapshot,board,meeting,"","",manifest["original_sha256"],"NEEDS_EFFECTIVE_AND_PAYMENT_EVIDENCE"])
    table(out/"corporate_action_queue.csv",["code","dividend_year_raw","term","term_range_raw","sequence","stage",
          "publication_snapshot","board_day","meeting_day","ex_day","payment_day","raw_sha256","status"],review)
    return {"proposal_records_indexed":len(review),"records_with_board_date":sum(bool(r[7]) for r in review),
            "records_with_shareholder_meeting_date":sum(bool(r[8]) for r in review),
            "source_status_counts":dict(stages),"actual_entitlements_verified":0,"all_event_types_covered":False}


def quality(inputs, state, out):
    gaps = checked_zip(inputs["gaps.zip"])
    calendar = base64.b64decode(state["calendar_raw"],validate=True)
    require(digest(calendar) == state["calendar_source_sha256"], "Checkpoint calendar member SHA mismatch")
    days = sorted(state["market"])
    require(days[-1] == WINDOW_END and days == calendar_days(calendar,digest(canonical(days))),
            "Market calendar differs from frozen official coverage")
    dated = {(x["code"],x["halt"],x["resume"]):x for x in json.loads(inputs["selected_events.json"])}
    queue = []
    for row in rows(gaps["missing_sessions_between_observations.csv"]):
        lo = bisect_right(days,row["last_raw_before"])
        hi = bisect_left(days,row["next_raw"])
        require(lo < hi and days[lo] == row["first_session_without_row"]
                and days[hi-1] == row["last_session_without_row"] and hi-lo == int(row["sessions"]),
                "Gap ledger disagrees with session calendar")
        event = dated.get((row["code"],days[lo],row["next_raw"]),{})
        queue.append([row["code"],row["last_raw_before"],days[lo],days[hi-1],row["next_raw"],hi-lo,
                      event.get("category",""),event.get("source",""),"DATED_LEAD" if event else "NEEDS_REVIEW"])
    require(len({(r[0],r[2],r[4]) for r in queue}) == len(queue), "Duplicate gap interval")
    table(out/"price_gap_queue.csv",["code","last_row","gap_start","gap_end","next_row","sessions","event","source",
                                     "status"],sorted(queue,key=lambda r:(r[-1]!="NEEDS_REVIEW",-r[5],r[0],r[2])))
    reviews = [[window,code,r["rows"],r["unpriced"],"|".join(r["off_calendar"]),r["raw_sha256"]]
               for window, codes in state["stocks"].items() for code,r in codes.items()
               if r["unpriced"] or r["off_calendar"]]
    table(out/"price_row_review_queue.csv",["period","code","rows","review_rows","off_calendar_days","raw_sha256"],
          sorted(reviews,key=lambda r:(-r[3],r[0],r[1])))
    return {"intervals_calendar_replayed":len(queue),"missing_symbol_sessions":sum(r[5] for r in queue),
            "with_known_dated_lead":sum(r[-1]=="DATED_LEAD" for r in queue),
            "source_responses_with_row_flags":len(reviews),"rows_requiring_price_or_status_review":sum(r[3] for r in reviews),
            "off_calendar_row_count":sum(len(r[4].split("|")) for r in reviews if r[4])}


TRACKS = {"pit":pit,"corporate_actions":actions,"price_quality":quality}


def run_track(name, inputs, state, output):
    target = output/name
    target.mkdir()
    try:
        result = {"state":"REVIEW_REQUIRED",**TRACKS[name](inputs,state,target)}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {"state":"FAILED","error_type":type(exc).__name__,"error":str(exc)}
    (target/"progress.json").write_bytes(canonical(result))
    return name,result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("checkpoint","evidence","market-qa","output"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--track",choices=TRACKS,action="append")
    a = p.parse_args()
    inputs = archive(a.evidence,EVIDENCE_SHA)
    state = json.loads(archive(a.checkpoint,CHECKPOINT_SHA)["state.json"])
    market_members = archive(a.market_qa,MARKET_QA_SHA)
    market_qa = json.loads(market_members["quality.json"])
    verified_days = rows(market_members["market_verified_days.csv"])
    require(set(state["stocks"]) == set(market_qa["stock_source_windows"])
            and {p:len(x) for p,x in state["stocks"].items()} == market_qa["stock_source_windows"]
            and state["calendar_count"] == market_qa["official_close_calendar_matched"] == len(verified_days)
            and sorted(state["market"]) == [r["date"] for r in verified_days if r["close_matches"] == "True"],
            "Coverage differs from accepted manifest")
    a.output.mkdir(parents=True,exist_ok=False)
    names = sorted(set(a.track or TRACKS))
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        futures = [pool.submit(run_track,name,inputs,state,a.output) for name in names]
        progress = dict(job.result() for job in futures)
    summary = {"tracks":progress,"checkpoint_sha256":CHECKPOINT_SHA,"evidence_sha256":EVIDENCE_SHA,
               "market_qa_sha256":MARKET_QA_SHA,"finmind_data_requests":0,"strategy_approval_required":True}
    (a.output/"progress.json").write_bytes(canonical(summary))
    print(json.dumps(summary,ensure_ascii=False))
    if any(s["state"] == "FAILED" for s in progress.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
