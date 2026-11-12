"""Generic stock/issuer-day historical execution-evidence state machine.

Research-only source-quality/point-in-time feasibility, NEVER a broker order
simulator or a trading signal. Pure decision rules support any stock ID.
An offline, immutable original-source example combines historical TPEx 6149
and 8053 issuer/day records. Missing a code from a special-trading table is
NOT proof that the instrument traded normally; a price quote or nonzero
reported thousand-share volume does NOT guarantee executable order fills.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from datetime import date, datetime
from pathlib import Path

from research_backtest.historic_6149_tpex_source_tristate_gate import (
    THREE_SIGNAL_ZIP_SHA, SEPT_STATUS_ZIP_SHA, OFFICIAL_MONTH_ZIP_SHA,
    derived as replay_6149_originals,
)
from research_backtest.historic8053_six_official_sample_event_path_link import (
    OFFICIAL_SHA as OFFICIAL_8053_ZIP_SHA,
    approved_official_samples,
    unzip as checked_original_8053_zip,
)

SCHEMA = "ISSUER_DAY_ASOF_NO_FILL_IMPUTATION_V1"
PRICE = "OFFICIAL_OPEN_CLOSE_PRICED"
UNPRICED = "OFFICIAL_ROW_UNPRICED"
NO_QUOTE = "NO_OFFICIAL_STOCK_QUOTE_ROW"
UNKNOWN_PRICE = "NO_INDEPENDENT_QUOTE_PROOF"

UNKNOWN_STATUS = "UNKNOWN_NOT_LISTED_IN_SPECIAL_STATUS"
PERIODIC = "CONFIRMED_PERIODIC"
ALTERED = "CONFIRMED_ALTERED"
STOPPED = "CONFIRMED_STOPPED_ON_DATE"
NORMAL = "INDEPENDENTLY_VERIFIED_NORMAL_ASOF"
UNKNOWN_MARKET = "UNKNOWN_EXCHANGE_SESSION"
OPEN_MARKET = "INDEPENDENTLY_VERIFIED_OPEN_SESSION"
CLOSED_MARKET = "INDEPENDENTLY_VERIFIED_CLOSED_SESSION"

GATES = (
    "DENY_CONFIRMED_EXCHANGE_CLOSED",
    "DENY_CONFIRMED_STOCK_STOPPED",
    "REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC",
    "REVIEW_NO_QUOTED_EXECUTION_PRICE",
    "REVIEW_PERIODIC_AUCTION_AND_QUEUE",
    "REVIEW_ALTERED_TRADE_REQUIREMENTS",
    "REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL",
    "REVIEW_EXCHANGE_SESSION_UNVERIFIED",
    "REVIEW_ISSUER_CLASS_AND_VENUE_PIT_UNVERIFIED",
    "REVIEW_STATUS_PUBLICATION_TIME_UNVERIFIED",
    "REVIEW_ORDER_PRICE_LIMIT_SETTLEMENT_UNVERIFIED",
    "CANDIDATE_ONLY_FOR_ORDER_BOOK_SIM_NOT_A_REAL_FILL",
)
COLUMNS = (
    "stock_id", "date", "original_source_kind", "original_official_status_sha256",
    "original_official_quote_source_sha256", "official_issuer_name",
    "official_special_status", "official_batch_auction_minutes",
    "exchange_session_independently_verified", "official_quote_state",
    "reported_official_thousand_share_volume", "official_open_close_quoted",
    "execution_evidence_gate", "historical_T_signal_date_if_in_archived_cohort",
    "is_Tplus1_future_observability", "status_publication_time_at_signal_T_verified",
    "issuer_ordinary_share_and_venue_PIT_verified",
    "daily_price_limit_queue_cash_settlement_fills_verified",
    "never_a_confirmed_realized_fill",
)

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def canonical(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")

def timestamp_verified_asof(publication_timestamp: str | None,
                            cutoff_timestamp: str | None) -> bool:
    """Explicit timezone-aware timestamps; no retrospective date-only promotion."""
    if not publication_timestamp or not cutoff_timestamp:
        return False
    try:
        publication = datetime.fromisoformat(publication_timestamp)
        cutoff = datetime.fromisoformat(cutoff_timestamp)
    except ValueError:
        return False
    if publication.tzinfo is None or cutoff.tzinfo is None:
        return False
    return publication <= cutoff

def feature_known_at_signal(*, dated_stock_day: str, signal_T_day: str,
                            publication_timestamp: str | None,
                            T_cutoff: str | None) -> bool:
    """T+1 issuer status may be execution QA, but never a T-close predictor."""
    try:
        stock_day = date.fromisoformat(dated_stock_day)
        signal_day = date.fromisoformat(signal_T_day)
    except ValueError:
        return False
    if stock_day > signal_day:
        return False
    return timestamp_verified_asof(publication_timestamp, T_cutoff)

def gate(*, market_session: str, special_status: str, quote_state: str,
         ordinary_share_pit_verified: bool = False,
         status_published_before_order: bool = False,
         order_price_limit_settlement_verified: bool = False) -> str:
    """Only a *candidate for separate order-book simulation* can ever PASS.

    No condition in this function claims a filled order. A dated stop blocks
    the stock/day; its absence in an EXCEPTIONAL status table does not confirm
    normal trading. Unknown/zero-priced source stays REVIEW, not zero return.
    """
    if market_session not in (UNKNOWN_MARKET, OPEN_MARKET, CLOSED_MARKET):
        raise ValueError("Unsupported exchange session category")
    if special_status not in (UNKNOWN_STATUS, PERIODIC, ALTERED, STOPPED, NORMAL):
        raise ValueError("Unsupported date-specific special trading category")
    if quote_state not in (PRICE, UNPRICED, NO_QUOTE, UNKNOWN_PRICE):
        raise ValueError("Unsupported original official quote state")
    if market_session == CLOSED_MARKET:
        return "DENY_CONFIRMED_EXCHANGE_CLOSED"
    if special_status == STOPPED:
        return "DENY_CONFIRMED_STOCK_STOPPED"
    if quote_state != PRICE:
        if special_status == PERIODIC:
            return "REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC"
        return "REVIEW_NO_QUOTED_EXECUTION_PRICE"
    if special_status == PERIODIC:
        return "REVIEW_PERIODIC_AUCTION_AND_QUEUE"
    if special_status == ALTERED:
        return "REVIEW_ALTERED_TRADE_REQUIREMENTS"
    if special_status == UNKNOWN_STATUS:
        return "REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL"
    if market_session != OPEN_MARKET:
        return "REVIEW_EXCHANGE_SESSION_UNVERIFIED"
    if not ordinary_share_pit_verified:
        return "REVIEW_ISSUER_CLASS_AND_VENUE_PIT_UNVERIFIED"
    if not status_published_before_order:
        return "REVIEW_STATUS_PUBLICATION_TIME_UNVERIFIED"
    if not order_price_limit_settlement_verified:
        return "REVIEW_ORDER_PRICE_LIMIT_SETTLEMENT_UNVERIFIED"
    return "CANDIDATE_ONLY_FOR_ORDER_BOOK_SIM_NOT_A_REAL_FILL"

def archive_rows(raw6149three: bytes, raw6149status: bytes,
                 raw6149month: bytes, raw8053official: bytes) -> dict[str,bytes]:
    """All source bytes rechecked through prior independent original-source modules."""
    prior = replay_6149_originals(raw6149three, raw6149status, raw6149month)
    m6149 = json.loads(prior["manifest.json"])
    original6149 = list(csv.DictReader(io.StringIO(
        prior["6149_official_historic_day_trading_gates.csv"].decode("utf-8"))))
    if m6149["historical_status_snapshots"] != 12 or len(original6149) != 12:
        raise ValueError("Original TPEx 6149 exact 12 historic stock-days changed")
    known8053, quotes8053 = approved_official_samples(raw8053official)
    zip8053 = checked_original_8053_zip(raw8053official, OFFICIAL_8053_ZIP_SHA)
    audit8053 = json.loads(zip8053["manifest.json"])
    if (audit8053.get("requests_performed") != 11
        or audit8053.get("public_source_blocked") is not False
        or len(known8053) != 6 or len(quotes8053) != 6):
        raise ValueError("Original 8053 exact six official stock-days not independently verified")
    originals8053 = audit8053["original_public_tpex_response_audit"]
    status8053 = {
        r["requested"].replace("/", "-"): r for r in originals8053
        if r["kind"] == "status"
    }
    source8053quotes = {
        r["requested"][:7]:r for r in originals8053 if r["kind"] == "quote"
    }
    if len(status8053) != 6 or len(source8053quotes) != 5:
        raise ValueError("Original 8053 fixed official price/status source count changed")
    result = []
    for source in original6149:
        raw_status = source["day_special_status"]
        if raw_status == "UNKNOWN_NOT_LISTED_IN_SPECIAL_STATUS_TABLE":
            status = UNKNOWN_STATUS
        elif raw_status == "CONFIRMED_RESTRICTED_PERIODIC_30MIN":
            status = PERIODIC
        elif raw_status == "CONFIRMED_STOPPED_ON_THIS_DATE":
            status = STOPPED
        else:
            raise ValueError("6149 original official issuer/day status unexpectedly new")
        quoted = source["official_price_quote_present"] == "True"
        if quoted:
            opening, closing = source["official_quoted_open"], source["official_quoted_close"]
            if not opening or not closing or float(opening)<=0 or float(closing)<=0:
                raise ValueError("Original 6149 purported valid quote lacks positive open and close")
            quote_state = PRICE
        else:
            if source["official_quoted_open"] or source["official_quoted_close"]:
                raise ValueError("Original 6149 missing quote got invented price")
            quote_state = NO_QUOTE
        day=source["date"]
        t=source["signal_t_date"] or None
        if source["source_tplus1_leg"] == "True" and (not t or day <= t):
            raise ValueError("6149 T+1 ex-post source day mislabelled as T-known")
        result.append({
            "stock_id":"6149","date":day,"original_source_kind":"6149_HASH_REPLAY_TPEX",
            "original_official_status_sha256":source["source_daily_body_sha256"],
            "original_official_quote_source_sha256":OFFICIAL_MONTH_ZIP_SHA,
            "official_issuer_name":source["official_reported_name"] or None,
            "official_special_status":status,
            "official_batch_auction_minutes":(
                int(source["periodic_interval_minutes"])
                if status==PERIODIC else None),
            "exchange_session_independently_verified":UNKNOWN_MARKET,
            "official_quote_state":quote_state,
            "reported_official_thousand_share_volume":(
                int(source["official_quote_volume_thousand_shares"])
                if source["official_quote_volume_thousand_shares"] else None),
            "official_open_close_quoted":quoted,
            "execution_evidence_gate":gate(market_session=UNKNOWN_MARKET,
                                            special_status=status,quote_state=quote_state),
            "historical_T_signal_date_if_in_archived_cohort":t,
            "is_Tplus1_future_observability":source["source_tplus1_leg"]=="True",
            "status_publication_time_at_signal_T_verified":False,
            "issuer_ordinary_share_and_venue_PIT_verified":False,
            "daily_price_limit_queue_cash_settlement_fills_verified":False,
            "never_a_confirmed_realized_fill":True,
        })
    for day in sorted(known8053):
        statusrow = known8053[day]
        quote = quotes8053[day]
        if (statusrow["changed"] not in ("Y","Ｙ")
            or statusrow["periodic"] not in ("Y","Ｙ")
            or statusrow["stopped"] in ("Y","Ｙ")):
            raise ValueError("Original 8053 official changed/periodic source flags drifted")
        if quote["official_open"] is not None or quote["official_close"] is not None:
            raise ValueError("Original 8053 NO-price source would be overwritten")
        batch = statusrow["batch_minutes"]
        if batch not in ("", "030", "30"):
            raise ValueError("Unsupported original 8053 batch time data")
        month=day[:7].replace("-","/")
        rstatus=status8053[day]
        rquote=source8053quotes[month]
        if not rstatus["sha256"] or not rquote["sha256"]:
            raise ValueError("Missing pinned original TPEx 8053 original source response SHA")
        result.append({
            "stock_id":"8053","date":day,"original_source_kind":"8053_PUBLIC_ORIGINAL_TPEX",
            "original_official_status_sha256":rstatus["sha256"],
            "original_official_quote_source_sha256":rquote["sha256"],
            "official_issuer_name":statusrow["name"],
            "official_special_status":PERIODIC,
            "official_batch_auction_minutes":int(batch) if batch else None,
            "exchange_session_independently_verified":UNKNOWN_MARKET,
            "official_quote_state":UNPRICED,
            "reported_official_thousand_share_volume":quote["official_thousand_shares"],
            "official_open_close_quoted":False,
            "execution_evidence_gate":gate(market_session=UNKNOWN_MARKET,
                                            special_status=PERIODIC,quote_state=UNPRICED),
            "historical_T_signal_date_if_in_archived_cohort":None,
            "is_Tplus1_future_observability":False,
            "status_publication_time_at_signal_T_verified":False,
            "issuer_ordinary_share_and_venue_PIT_verified":False,
            "daily_price_limit_queue_cash_settlement_fills_verified":False,
            "never_a_confirmed_realized_fill":True,
        })
    if len(result)!=18 or len({(r["stock_id"],r["date"]) for r in result})!=18:
        raise ValueError("Original historic issuer/day join has missing or duplicated dates")
    rows=sorted(result,key=lambda r:(r["stock_id"],r["date"]))
    from collections import Counter
    counts=dict(sorted(Counter(r["execution_evidence_gate"] for r in rows).items()))
    expected={
        "DENY_CONFIRMED_STOCK_STOPPED":1,
        "REVIEW_NO_QUOTED_EXECUTION_PRICE":2,
        "REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC":6,
        "REVIEW_PERIODIC_AUCTION_AND_QUEUE":3,
        "REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL":6,
    }
    if counts != expected:
        raise ValueError("Original official 6149/8053 18-day fail-closed classifications changed")
    if any(not r["never_a_confirmed_realized_fill"] or
           r["status_publication_time_at_signal_T_verified"] or
           r["issuer_ordinary_share_and_venue_PIT_verified"] for r in rows):
        raise ValueError("Unverified ex-ante feature/membership/fill claim in real source")
    output=io.StringIO(newline="")
    writer=csv.DictWriter(output,fieldnames=COLUMNS,lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    encoded=output.getvalue().encode("utf-8")
    meta={
        "schema_version":1,"state":SCHEMA,
        "exact_6149_original_three_events_zip_sha256":THREE_SIGNAL_ZIP_SHA,
        "exact_6149_original_september_status_zip_sha256":SEPT_STATUS_ZIP_SHA,
        "exact_6149_official_quote_months_zip_sha256":OFFICIAL_MONTH_ZIP_SHA,
        "exact_8053_original_official_status_and_quote_zip_sha256":OFFICIAL_8053_ZIP_SHA,
        "original_6149_historic_status_days":12,
        "original_8053_historic_status_days":6,
        "classified_original_official_issuer_days":len(rows),
        "original_dated_evidence_gates":counts,
        "confirmed_normal_tradability_days":0,
        "independent_official_full_exchange_session_calendar_present":False,
        "historical_Tclose_publication_times_proven":False,
        "real_order_queue_fills_tax_or_rights_proven":False,
        "original_16_code_2232_red_2x_signal_denominator_untouched":True,
        "real_2006_2025_full_market_PIT_membership_verified":False,
        "no_new_market_or_provider_HTTP_queries":True,
        "finite_offline_original_replay_only":True,
        "finmind_previous_original_archive_NONCOMMERCIAL_PRIVATE_ONLY":True,
        "csv_sha256":sha(encoded),"csv_bytes":len(encoded),
    }
    return {
        "two_issuers_18_historic_days_source_execution_gates.csv":encoded,
        "manifest.json":canonical(meta),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED","errors":[],
            "no_normal_from_absent_special_table":True,
            "historical_at_T_feature_contemporaneity_unverified":True,
            "no_real_fill_or_portfolio_PnL_calculated":True,
        }),
    }

def main():
    p=argparse.ArgumentParser()
    for flag in ("source-6149-three","source-6149-status","source-6149-months","source-8053"):
        p.add_argument("--"+flag,required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    outputs=archive_rows(a.source_6149_three.read_bytes(),
                         a.source_6149_status.read_bytes(),
                         a.source_6149_months.read_bytes(),
                         a.source_8053.read_bytes())
    if a.verify:
        for k,blob in outputs.items():
            f=a.out/k
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=blob:
                raise ValueError("Independent original official replay changed output bytes: "+k)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for k,blob in outputs.items(): (a.out/k).write_bytes(blob)
    m=json.loads(outputs["manifest.json"])
    print(json.dumps({"status":"STOP_REVIEW_REQUIRED",
        "official_verified_issuer_days":m["classified_original_official_issuer_days"],
        "state_counts":m["original_dated_evidence_gates"],
        "auto_verified":a.verify,"confirmed_real_fill":False},
        ensure_ascii=False,sort_keys=True))

if __name__ == "__main__":
    main()
