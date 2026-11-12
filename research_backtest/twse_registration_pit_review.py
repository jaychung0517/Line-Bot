"""Two official MOEA company-rename reviews; read ONLY prior GitHub artifact.

Manual government URL evidence, NOT a raw archived MOEA registry snapshot.
Company legal identity != security/listing episode != buy eligibility.
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path

OLD_RUN = 43151992363
PRIOR_SHA = "2cdea78c78b1fa922a05044719f9d50b71bc0da568f978231a2953a166ab7f1b"
LIST_SHA = "59c11d71af978446cdf987be80910d6ec126594944342e3d81189f11a5c23844"
EXIT_SHA = "3ba1395a7549d8ebee35c02350bb5470c9cdde68ddc4339a461b6d19953a9228"
RULE_DATE = dt.date(2025, 1, 6)
TWSE_RULE_URL = "https://www.twse.com.tw/staticFiles/news/news/tsecnews/8a8216d693d24db20193d3704ed30005.pdf"
CASES = {
    "2432": dict(reg="22089345",old="倚天資訊",new="倚天酷碁-創",
                 exit="2008-09-01",start="2023-05-31",rename="2021-06-03",
                 registry="https://findbiz.nat.gov.tw/fts/company/22089345",
                 innovation_at_start=True),
    "8497": dict(reg="11330555",old="格威傳媒",new="聯廣",
                 exit="2020-10-30",start="2018-03-23",rename="2022-05-17",
                 registry="https://findbiz.nat.gov.tw/fts/company/11330555",
                 innovation_at_start=False),
}
FIELDS = ("code","legal_registration_id","name_change_date","old_listing_exit",
          "newlisting_recorded_date","registry_url","source_latest_name_postdates_exit",
          "source_latest_name_postdates_start","separate_listing_episode",
          "registered_rename_evidence_manual","issuer_interval_verified",
          "pit_name_verified","price_continuity_allowed","tradable_buy_verified")
SAFETY = ("historical_universe_verified","full_market_backtest_enabled",
          "issuer_day_history_verified","full_pit_verified","all_trades_authorized")


def sha(raw): return hashlib.sha256(raw).hexdigest()


def innovation_buy_rule(day, board, qualified=False, signed_risk_notice=False):
    """Only board-level requirement; a True check never authorizes a fill."""
    d=dt.date.fromisoformat(day)
    if board!="TWSE_INNOVATION":
        return {"state":"BOARD_UNVERIFIED","requirement_met":None,"fill_allowed":False}
    if d<RULE_DATE:
        return {"state":"QUALIFIED_ONLY","requirement_met":bool(qualified and signed_risk_notice),
                "fill_allowed":False}
    return {"state":"RISK_NOTICE_BEFORE_FIRST_BUY",
            "requirement_met":bool(signed_risk_notice),"fill_allowed":False}


def replay(prior, source_sha=PRIOR_SHA, expected_count=94):
    if prior.is_symlink() or not prior.is_dir():
        raise ValueError("Missing/unsafe source artifact")
    m=json.loads((prior/"manifest.json").read_text(encoding="utf-8"))
    q=json.loads((prior/"quality_gate.json").read_text(encoding="utf-8"))
    if (m.get("state")!="TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY" or
        m.get("matched_code_pairs")!=expected_count or
        m.get("source_raw_sha256")!={"twse_11542":LIST_SHA,"twse_11543":EXIT_SHA} or
        m.get("full_market_backtest_enabled") is not False or
        q.get("status")!="STOP_REVIEW_REQUIRED" or q.get("errors")!=[]):
        raise ValueError("Previous source gate or identity altered")
    p=prior/"code_overlap_candidates.csv"
    if p.is_symlink() or not p.is_file():
        raise ValueError("Source evidence missing/unsafe")
    raw=p.read_bytes()
    if (sha(raw)!=source_sha or sha(raw)!=m.get("code_overlap_candidates.csv_sha256")
        or len(raw)!=m.get("code_overlap_candidates.csv_bytes")):
        raise ValueError("Prior source SHA256 mismatch")
    entries=list(csv.DictReader(io.StringIO(raw.decode("utf-8"),newline="")))
    by={r["code"]:r for r in entries}
    if len(entries)!=expected_count or len(by)!=expected_count:
        raise ValueError("Prior code-overlap count changed")
    rows=[]
    for code,c in sorted(CASES.items()):
        x=by.get(code)
        if not x or tuple(x.get(k) for k in ("delisted_name","newlisting_name",
                "source_delisting_date","source_listing_date"))!=(
                c["old"],c["new"],c["exit"],c["start"]):
            raise ValueError("Government case does not match archived TWSE pair")
        start=dt.date.fromisoformat(c["start"])
        exit=dt.date.fromisoformat(c["exit"])
        rename=dt.date.fromisoformat(c["rename"])
        future_exit=rename>exit
        future_start=rename>start
        gap=start>exit
        if (code=="2432" and not (gap and future_exit and not future_start)) or (
            code=="8497" and not (future_exit and future_start and not gap)):
            raise ValueError("Manual government name-change chronology inconsistent")
        rows.append(dict(code=code,legal_registration_id=c["reg"],
            name_change_date=c["rename"],old_listing_exit=c["exit"],
            newlisting_recorded_date=c["start"],registry_url=c["registry"],
            source_latest_name_postdates_exit=future_exit,
            source_latest_name_postdates_start=future_start,
            separate_listing_episode=gap,registered_rename_evidence_manual=True,
            issuer_interval_verified=False,pit_name_verified=False,
            price_continuity_allowed=False,tradable_buy_verified=False))
    result=dict(schema_version=1,state="TWO_GOVERNMENT_RENAME_LEADS_REVIEWED",
        prior_run=OLD_RUN,prior_csv_sha256=sha(raw),
        official_registry_pages_archived=False,reviewed_case_count=2,
        unresolved_overlap_codes=expected_count-2,
        ex_post_future_name_codes=[r["code"] for r in rows
            if r["source_latest_name_postdates_start"]],
        separate_episode_codes=[r["code"] for r in rows if r["separate_listing_episode"]],
        innovation_rule_change=RULE_DATE.isoformat(),twse_rule_source=TWSE_RULE_URL,
        **{k:False for k in SAFETY})
    return result,rows


def encode(rows):
    s=io.StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=FIELDS,lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode("utf-8")


def run(prior,out,**kw):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,rows=replay(prior,**kw)
        b=encode(rows)
        (out/"two_registration_review_cases.csv").write_bytes(b)
        m.update(output_sha256=sha(b),output_bytes=len(b))
    except (OSError,ValueError,TypeError,KeyError,IndexError) as e:
        m=dict(schema_version=1,state="STOP_ERROR",reason=str(e)[:200],
               **{k:False for k in SAFETY})
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return m


def verify(prior,out,**kw):
    errors=[]
    try:
        m=json.loads((out/"manifest.json").read_text())
        expected,rows=replay(prior,**kw)
        if m.get("state")!="TWO_GOVERNMENT_RENAME_LEADS_REVIEWED":
            errors.append("Unexpected evidence state")
        for k in SAFETY:
            if m.get(k) is not False:
                errors.append("Unverified market/PIT flag promoted: "+k)
        for k,v in expected.items():
            if m.get(k)!=v:
                errors.append("Unreproducible source metadata: "+k)
        p=out/"two_registration_review_cases.csv"
        if not p.is_file() or p.is_symlink():
            errors.append("Missing/symlinked derived cases")
        else:
            b=p.read_bytes()
            if b!=encode(rows) or sha(b)!=m.get("output_sha256") or len(b)!=m.get("output_bytes"):
                errors.append("Derived case SHA256/source replay mismatch")
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        errors.append("Prior source or derived metadata failed independent replay")
    q=dict(status="STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        exit_code=2 if errors else 3,errors=errors,
        pending=[
          "MOEA registry URL facts manually reviewed; original registry pages NOT archived in CI",
          "2432 same registered entity name-change is NOT proof of uninterrupted 2008-2023 listed price series",
          "8497 latest company name changed in 2022 after its 2018 start and 2020 exit: do not leak future names",
          "Innovation Board only qualified investors through 2025-01-05; from 2025-01-06 risk notice/account permissions still matter",
          "92 other code pairs, full issuer-day universe, TPEx transfers, corporate actions and OHLCV remain unresolved"
        ],historical_universe_verified=False,full_market_backtest_enabled=False,
        next_stage_started=False)
    (out/"quality_gate.json").write_text(json.dumps(q,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return q


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("twse-registration-pit-review"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        q=verify(a.prior,a.out)
        print(json.dumps(q,ensure_ascii=False))
        raise SystemExit(q["exit_code"])
    m=run(a.prior,a.out)
    print(json.dumps({k:m.get(k) for k in ("state","reviewed_case_count",
        "unresolved_overlap_codes","ex_post_future_name_codes",
        "separate_episode_codes","reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
