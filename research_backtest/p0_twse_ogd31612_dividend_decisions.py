"""P0 source-specific OGD #31612 listed equity dividend DECISION events.

Precisely ONE official Taiwan Government Open Data License 1.0 public API GET.
Original vendor JSON remains private and source-SHA-verifiable. Decision-stage
cash/stock proposals are NOT ex-dividend entitlement, payment, corporate-action
effective-date, issuer-PIT history, or tradeable as-of T-1 signal.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date,datetime,timezone
from decimal import Decimal,InvalidOperation
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.error
import urllib.request

SOURCE="https://openapi.twse.com.tw/v1/opendata/t187ap45_L"
PORTAL="https://data.gov.tw/dataset/31612"
LICENSE="https://data.gov.tw/license"
LICENSE_NAME="政府資料開放授權條款－第1版"
SCHEMA="P0_TWSE_OGD31612_DIVIDEND_PROPOSAL_DECISION_ASOF_GATE_V1"
ORIGINAL="ogd31612_original_listed_dividend_decisions.json"
DERIVED="ogd31612_issuer_dividend_decisions_expost.csv"
MAX_BYTES=16*1024*1024
MIN_ROWS=100
MAX_ROWS=25000
REQUIRED=(
    "出表日期","公司代號","公司名稱","決議（擬議）進度",
    "股利年度","股利所屬年(季)度","股利所屬期間","期別",
    "董事會（擬議）股利分派日","股東會日期",
    "股東配發-盈餘分配之現金股利(元/股)",
    "股東配發-法定盈餘公積發放之現金(元/股)",
    "股東配發-資本公積發放之現金(元/股)",
    "股東配發-盈餘轉增資配股(元/股)",
    "股東配發-法定盈餘公積轉增資配股(元/股)",
    "股東配發-資本公積轉增資配股(元/股)",
    "股東配發-股東配股總股數(股)",
)
NUMERIC_SOURCE={
    "cash_earnings_twd_per_share":"股東配發-盈餘分配之現金股利(元/股)",
    "cash_legal_reserve_twd_per_share":"股東配發-法定盈餘公積發放之現金(元/股)",
    "cash_capital_reserve_twd_per_share":"股東配發-資本公積發放之現金(元/股)",
    "stock_earnings_twd_per_share":"股東配發-盈餘轉增資配股(元/股)",
    "stock_legal_reserve_twd_per_share":"股東配發-法定盈餘公積轉增資配股(元/股)",
    "stock_capital_reserve_twd_per_share":"股東配發-資本公積轉增資配股(元/股)",
    "reported_stock_distribution_total_shares":"股東配發-股東配股總股數(股)",
}
COLUMNS=(
    "source_report_asof_date","source_security_code","source_issuer_name",
    "proposal_or_resolution_stage","source_dividend_fiscal_year",
    "source_dividend_quarter","source_dividend_fiscal_period",
    "source_period_sequence","reported_board_proposal_or_decision_day",
    "reported_shareholder_meeting_day",
    *NUMERIC_SOURCE.keys(),
    "source_original_sha256",
    "ordinary_share_PIT_issuer_verified",
    "decision_historically_public_at_reported_board_day_verified",
    "actual_ex_rights_or_ex_dividend_day_verified",
    "actual_entitlement_and_payment_recorded",
    "corporate_action_adjustment_tradeable_R_verified",
)


def canonical(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf-8")


def sha(data:bytes)->str:
    return hashlib.sha256(data).hexdigest()


def roc_day(text):
    s=str(text or "").strip()
    if s in ("","0","-","--","待定","未定","尚未確定"):
        return None
    m=re.fullmatch(r"(\d{3,4})[/.-]?(\d{2})[/.-]?(\d{2})",s)
    if m is None:
        raise ValueError("Unknown source ROC or Gregorian event date")
    y,mo,d=(int(x) for x in m.groups())
    y=y+1911 if y<1911 else y
    day=date(y,mo,d)
    if not 1980<=day.year<=2100:
        raise ValueError("Source event date outside supported calendar scope")
    return day.isoformat()


def fiscal_year(value):
    s=str(value or "").strip()
    if not re.fullmatch(r"\d{2,4}",s):
        raise ValueError("Dividend fiscal year missing/invalid")
    y=int(s)
    y=y+1911 if y<1911 else y
    if not 1980<=y<=2100:
        raise ValueError("Dividend fiscal year invalid")
    return str(y)


def money(value):
    s=str(value or "").replace(",","").strip()
    if s in ("","-","--","N/A","不適用","待定"):
        return ""
    try:
        d=Decimal(s)
    except (ValueError,InvalidOperation) as e:
        raise ValueError("Unrecognized dividend source decimal") from e
    if not d.is_finite() or d<0:
        raise ValueError("Dividend per-share cash/stock source numeric negative/nonfinite")
    return format(d,"f")


def normalize(raw:bytes):
    if not raw or len(raw)>MAX_BYTES or raw.lstrip()[:1]!=b"[":
        raise ValueError("OGD dividend source is not a valid full JSON array")
    blob=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(blob,list) or not MIN_ROWS<=len(blob)<=MAX_ROWS:
        raise ValueError("OGD source absent or implausibly short/long")
    result=[]
    years=Counter()
    stages=Counter()
    codes=set()
    board_count=meeting_count=0
    cash_positive=stock_positive=0
    src_hash=sha(raw)
    for i,src in enumerate(blob):
        if not isinstance(src,dict) or any(k not in src for k in REQUIRED):
            raise ValueError(f"Official dividend OGD31612 source schema changed row {i}")
        code=str(src["公司代號"]).strip()
        name=str(src["公司名稱"]).strip()
        if not re.fullmatch(r"[0-9A-Za-z]{4,8}",code) or not name:
            raise ValueError("Source code/name invalid; special shares must remain unclassified")
        board=roc_day(src["董事會（擬議）股利分派日"])
        meeting=roc_day(src["股東會日期"])
        report=roc_day(src["出表日期"])
        fy=fiscal_year(src["股利年度"])
        vals={k:money(src[source]) for k,source in NUMERIC_SOURCE.items()}
        # The same issuer can report multiple quarters / decision changes.
        # Never de-duplicate or retroactively collapse amendments.
        row={
            "source_report_asof_date":report or "",
            "source_security_code":code,
            "source_issuer_name":name,
            "proposal_or_resolution_stage":str(src["決議（擬議）進度"]).strip(),
            "source_dividend_fiscal_year":fy,
            "source_dividend_quarter":str(src["股利所屬年(季)度"]).strip(),
            "source_dividend_fiscal_period":str(src["股利所屬期間"]).strip(),
            "source_period_sequence":str(src["期別"]).strip(),
            "reported_board_proposal_or_decision_day":board or "",
            "reported_shareholder_meeting_day":meeting or "",
            **vals,
            "source_original_sha256":src_hash,
            "ordinary_share_PIT_issuer_verified":False,
            "decision_historically_public_at_reported_board_day_verified":False,
            "actual_ex_rights_or_ex_dividend_day_verified":False,
            "actual_entitlement_and_payment_recorded":False,
            "corporate_action_adjustment_tradeable_R_verified":False,
        }
        board_count+=bool(board)
        meeting_count+=bool(meeting)
        cash_positive+=any(Decimal(vals[k] or "0")>0 for k in (
            "cash_earnings_twd_per_share","cash_legal_reserve_twd_per_share",
            "cash_capital_reserve_twd_per_share"))
        stock_positive+=any(Decimal(vals[k] or "0")>0 for k in (
            "stock_earnings_twd_per_share","stock_legal_reserve_twd_per_share",
            "stock_capital_reserve_twd_per_share"))
        codes.add(code)
        stages[row["proposal_or_resolution_stage"]]+=1
        years[fy]+=1
        result.append(row)
    result.sort(key=lambda x:(
        x["source_dividend_fiscal_year"],x["source_security_code"],
        x["source_dividend_quarter"],x["source_period_sequence"],
        x["reported_board_proposal_or_decision_day"],
        x["proposal_or_resolution_stage"],
    ))
    return result,{
        "observed_source_rows":len(result),
        "distinct_source_code_strings":len(codes),
        "min_dividend_fiscal_year":min(years),
        "max_dividend_fiscal_year":max(years),
        "dividend_fiscal_year_counts":dict(sorted(years.items())),
        "proposal_resolution_stages":dict(sorted(stages.items())),
        "source_rows_with_reported_board_proposal_day":board_count,
        "source_rows_with_reported_shareholder_day":meeting_count,
        "rows_with_any_positive_cash_per_share":cash_positive,
        "rows_with_any_positive_stock_distribution_per_share":stock_positive,
        "all_ordinary_share_histories_including_delisted_known":False,
        "historical_source_publication_time_at_T_verified":False,
        "ex_dividend_ex_rights_record_and_payment_timing_verified":False,
        "entitlements_and_capital_reductions_all_actions_complete":False,
        "source_is_dividend_proposals_not_executed_cashflow":True,
    }


def csv_bytes(rows):
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=COLUMNS,lineterminator="\n")
    writer.writeheader()
    for row in rows:
        if set(row)!=set(COLUMNS):
            raise ValueError("Expected only preregistered source decision columns")
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def download_once(*,opener=urllib.request.urlopen):
    req=urllib.request.Request(SOURCE,headers={
        "Accept":"application/json",
        "User-Agent":"TWVolumeResearchP0DividendDecisionsOGD31612/1.0",
    })
    with opener(req,timeout=25) as response:
        actual=response.geturl() if hasattr(response,"geturl") else SOURCE
        if actual!=SOURCE:
            raise ValueError("OGD #31612 official source redirect not authorized")
        b=response.read(MAX_BYTES+1)
    if len(b)>MAX_BYTES:
        raise ValueError("Official dividend JSON exceeds source max bytes")
    return b


def collect(out:Path,*,getter=download_once,now=None):
    out.mkdir(parents=True,exist_ok=False)
    acquired=(now or datetime.now(timezone.utc)).isoformat()
    manifest={
        "schema":SCHEMA,
        "official_source":SOURCE,
        "government_dataset":PORTAL,
        "source_license":LICENSE_NAME,
        "source_license_url":LICENSE,
        "retrieved_at_utc":acquired,
        "max_successful_official_requests":1,
        "source_status":"NOT_OBSERVED",
        "all_time_dividend_event_history_complete":False,
        "issuer_code_PIT_known":False,
        "ex_day_cash_and_share_entitlements_verified":False,
        "historical_asof_board_decision_publication_verified":False,
        "noncommercial_and_no_paid_market_vendor_calls":True,
    }
    try:
        raw=getter()
        if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:
            raise ValueError("Official original dividend source unavailable/oversize")
        (out/ORIGINAL).write_bytes(raw)
        manifest.update(original_sha256=sha(raw),original_bytes=len(raw))
        try:
            rows,summary=normalize(raw)
            der=csv_bytes(rows)
            (out/DERIVED).write_bytes(der)
            manifest.update(source_status="ORIGINAL_AND_DECISION_EVENTS_VERIFIED",
                            derived_sha256=sha(der),derived_bytes=len(der),
                            summary=summary)
        except (ValueError,UnicodeError,TypeError,KeyError) as e:
            manifest.update(source_status="SOURCE_SCHEMA_OR_CONTENT_UNVERIFIED",
                            source_error=type(e).__name__+": "+str(e)[:160])
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,
            ValueError,OSError) as e:
        manifest.update(source_status="SOURCE_ACCESS_UNAVAILABLE",
                        source_error=type(e).__name__+": "+str(e)[:160])
    (out/"manifest.json").write_bytes(canonical(manifest))
    (out/"quality_gate.json").write_bytes(canonical({
        "status":"STOP_REVIEW_REQUIRED",
        "source_dividend_decision_event_observations":
            "VERIFIED" if manifest["source_status"]=="ORIGINAL_AND_DECISION_EVENTS_VERIFIED"
            else "NOT_VERIFIED",
        "complete_2006_to_2026_TWSE_TPEX_ex_dividend_days":"NOT_VERIFIED",
        "issuer_PIT_common_stock_membership_including_delisted":"NOT_VERIFIED",
        "cash_dividend_payment_ex_date_and_record_date":"NOT_VERIFIED",
        "decision_day_historically_public_known_at_timestamp":"NOT_VERIFIED",
        "corporate_actions_refunds_mergers_rights_complete":"NOT_VERIFIED",
        "daily_issuer_OHLCV_500bar_full_history":"NOT_VERIFIED",
        "realized_after_cost_R_swing_profit":"NOT_COMPUTED",
    }))
    return manifest


def verify(out:Path):
    m=json.loads((out/"manifest.json").read_bytes())
    g=json.loads((out/"quality_gate.json").read_bytes())
    for key,v in {
        "schema":SCHEMA,"official_source":SOURCE,
        "government_dataset":PORTAL,"source_license":LICENSE_NAME,
        "source_license_url":LICENSE,"max_successful_official_requests":1,
        "all_time_dividend_event_history_complete":False,
        "issuer_code_PIT_known":False,
    }.items():
        if m.get(key)!=v:
            raise ValueError("Original market authority/license/rights changed "+key)
    success=m.get("source_status")=="ORIGINAL_AND_DECISION_EVENTS_VERIFIED"
    p=out/ORIGINAL
    if p.exists():
        if p.is_symlink():
            raise ValueError("Original private dividend JSON symlink not trusted")
        raw=p.read_bytes()
        if len(raw)!=m.get("original_bytes") or sha(raw)!=m.get("original_sha256"):
            raise ValueError("Original issuer dividend source SHA/size changed")
        if success:
            rows,summary=normalize(raw)
            d=csv_bytes(rows)
            derived=out/DERIVED
            if (derived.is_symlink() or not derived.is_file()
                or derived.read_bytes()!=d or len(d)!=m.get("derived_bytes")
                or sha(d)!=m.get("derived_sha256") or summary!=m.get("summary")):
                raise ValueError("Normalized dividend decision stage source replay mismatch")
        elif (out/DERIVED).exists():
            raise ValueError("Schema-unverified source cannot produce admitted dividends")
    elif success or m.get("original_sha256") is not None:
        raise ValueError("Original observed source missing")
    if (g.get("status")!="STOP_REVIEW_REQUIRED" or
        g.get("source_dividend_decision_event_observations")!=
          ("VERIFIED" if success else "NOT_VERIFIED") or
        g.get("cash_dividend_payment_ex_date_and_record_date")!="NOT_VERIFIED"):
        raise ValueError("Original source proposal falsely promoted to economic dividend payment")
    return {"official_source_SHA_verified":p.exists(),
            "normalized_source_verified":success,
            "source_rows":m.get("summary",{}).get("observed_source_rows"),
            "source_min_fiscal_year":m.get("summary",{}).get("min_dividend_fiscal_year"),
            "source_max_fiscal_year":m.get("summary",{}).get("max_dividend_fiscal_year"),
            "STOP_REVIEW_REQUIRED":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    value=verify(args.out) if args.verify else collect(args.out)
    print(json.dumps(value,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
