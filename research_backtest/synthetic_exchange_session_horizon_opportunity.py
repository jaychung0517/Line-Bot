"""Research-only EXCHANGE SESSION (not stock-K) T+1/T+3/T+5 opportunity QA.

This deliberately does not perform a real Taiwan-market backtest or an order
fill simulation. Every calendar date from T until each claimed future horizon
requires an explicitly verified exchange session record; UNKNOWN / missing
source dates prevent an aligned horizon. Every T+H is an OPEN EXCHANGE session
count, never an Hth valid per-stock K bar. Zero executed stock quotes and
per-stock suspensions do NOT delete open venue sessions from the count.

Day-specific issuer trade evidence is assessed through the existing generic
PIT/no-fill gate. A candidate for later order-book simulation is NOT a filled
order, mark to market or PnL. A blocked T+H exit is NOT silently moved to
the next observed stock K or assumed sold at a fictitious close.

Only hypothetical hand-written scenarios are included in this module. No
actual TWSE/TPEx market-calendar membership, issuer restrictions or broker
execution evidence has been independently acquired here.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from research_backtest.historic_issuer_day_execution_evidence_machine import (
    gate as issuer_day_gate,
    UNKNOWN_MARKET, OPEN_MARKET, CLOSED_MARKET,
    UNKNOWN_STATUS, PERIODIC, ALTERED, STOPPED, NORMAL,
    PRICE, UNPRICED, NO_QUOTE, UNKNOWN_PRICE,
)

SCHEMA = "SYNTHETIC_EXCHANGE_SESSION_VS_STOCK_K_ORDER_OPPORTUNITY_V1"
HORIZONS = (1, 3, 5)
MISSING_COVERAGE = "REVIEW_CALENDAR_MISSING_OR_UNKNOWN"
CENSORED = "RIGHT_CENSORED_IN_COMPLETE_RECORDED_WINDOW"
NOT_AN_ORDER = "NOT_A_REAL_OR_SIMULATED_FILLED_TRADE"

def canon(obj: object) -> bytes:
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,
                       separators=(",",":"))+"\n").encode("utf-8")

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def aware(value: datetime) -> bool:
    return (isinstance(value,datetime) and value.tzinfo is not None
            and value.utcoffset() is not None)

@dataclass(frozen=True)
class VenueSession:
    market: str
    day: date
    state: str
    published_at: datetime
    source_id: str
    independently_verified: bool

    def __post_init__(self):
        if self.market not in ("TWSE","TPEX") or type(self.day) is not date:
            raise ValueError("market and concrete calendar day are mandatory")
        if self.state not in ("OPEN","CLOSED","UNKNOWN"):
            raise ValueError("unsupported venue market-session value")
        if not aware(self.published_at) or not self.source_id:
            raise ValueError("official session source publication and timezone missing")
        if type(self.independently_verified) is not bool:
            raise ValueError("venue source verification cannot be assumed")

@dataclass(frozen=True)
class StockDay:
    stock_id: str
    market: str
    day: date
    special_status: str
    quote_state: str
    source_id: str
    published_at: datetime | None = None
    ordinary_share_pit_verified: bool = False
    constraints_verified: bool = False

    def __post_init__(self):
        if (not self.stock_id or self.market not in ("TWSE","TPEX")
            or type(self.day) is not date or not self.source_id):
            raise ValueError("issuer identity, venue and dated source required")
        if self.special_status not in (
            UNKNOWN_STATUS,PERIODIC,ALTERED,STOPPED,NORMAL
        ) or self.quote_state not in (PRICE,UNPRICED,NO_QUOTE,UNKNOWN_PRICE):
            raise ValueError("unsupported stock/day status or quote")
        if self.published_at is not None and not aware(self.published_at):
            raise ValueError("stock source publication time must be aware")
        if type(self.ordinary_share_pit_verified) is not bool or type(
            self.constraints_verified) is not bool:
            raise ValueError("PIT issuer and trading constraints must be actual booleans")

def timeline(*, event_T: date, market: str, sessions: tuple[VenueSession,...],
             horizons: tuple[int,...] = HORIZONS,
             event_decision_at: datetime | None = None) -> dict:
    """Retrospective *session labels*, never a complete-fills or T-known claim.

    Must have exactly one verified OPEN/CLOSED record for every calendar day
    between event T and each future target. Explicit weekends/holidays CLOSED
    are not blindly inferred from weekdays; missing means UNKNOWN.
    A complete calendar window with insufficient future OPEN dates yields
    a separately right-censored horizon, not a fabricated fifth stock K day.
    """
    if market not in ("TWSE","TPEX") or type(event_T) is not date:
        raise ValueError("invalid market or source T date")
    if event_decision_at is not None and not aware(event_decision_at):
        raise ValueError("event decision must be timezone aware")
    if (not isinstance(horizons,tuple) or not horizons or
        any(type(h) is not int or h <= 0 for h in horizons)
        or len(set(horizons)) != len(horizons)):
        raise ValueError("strictly positive unique horizon session counts required")
    if not sessions:
        return {"status":MISSING_COVERAGE,"targets":{},
                "source_asof_T_known":False}
    index:dict[date,VenueSession]={}
    for r in sessions:
        if r.market != market:
            raise ValueError("mixed venue session calendars are not fungible")
        if r.day in index:
            raise ValueError("duplicate/conflicting exchange session state")
        index[r.day]=r
    if event_T not in index or index[event_T].state!="OPEN" or not index[event_T].independently_verified:
        return {"status":MISSING_COVERAGE,"targets":{},
                "source_asof_T_known":False}
    if max(index) < event_T:
        return {"status":MISSING_COVERAGE,"targets":{},
                "source_asof_T_known":False}
    maxday=max(index)
    todays=[]
    day=event_T
    while day <= maxday:
        r=index.get(day)
        if r is None or r.state=="UNKNOWN" or not r.independently_verified:
            return {"status":MISSING_COVERAGE,"targets":{},
                    "first_unverified_day":day.isoformat(),
                    "source_asof_T_known":False}
        todays.append(r)
        day+=timedelta(days=1)
    opens=[r.day for r in todays if r.day>event_T and r.state=="OPEN"]
    all_known_asof=bool(event_decision_at) and all(
        r.published_at<=event_decision_at for r in todays
    )
    targets={}
    for h in horizons:
        if h<=len(opens):
            targets[str(h)]={
                "status":"SOURCE_SESSION_TARGET_OBSERVED_NOT_FILLED",
                "exchange_open_day":opens[h-1].isoformat(),
                "not_an_executable_stock_quote":True,
            }
        else:
            targets[str(h)]={
                "status":CENSORED,"exchange_open_day":None,
                "not_an_executable_stock_quote":True,
            }
    return {"status":"OFFICIAL_SESSION_EVIDENCE_WINDOW_ONLY",
            "targets":targets,
            "source_asof_T_known":all_known_asof,
            "first_unverified_day":None,
            "observed_exchange_open_days_after_T":len(opens),
            "observed_window_last_day":maxday.isoformat()}

def opportunity(*, event_T: date, market: str, stock_id: str,
                sessions: tuple[VenueSession,...],
                securities: tuple[StockDay,...],
                event_decision_at: datetime | None,
                horizons: tuple[int,...] = HORIZONS) -> dict:
    aligned=timeline(event_T=event_T,market=market,
                     sessions=sessions,horizons=horizons,
                     event_decision_at=event_decision_at)
    out={
        "schema":SCHEMA,
        "event_T":event_T.isoformat(),"market":market,"stock_id":stock_id,
        "source_type":"SYNTHETIC_HANDWRITTEN_NOT_TWSE_TPEX_FACT",
        "actual_broker_fills":0,"actual_order_records":0,
        "realized_pnl":None,"hypothetical_price_fill":None,
        "source_publication_known_at_original_T":aligned["source_asof_T_known"],
        "aligned_calendar":aligned["status"],
        "entry_Tplus1":None,"exit_Tplus3":None,"exit_Tplus5":None,
        "trade_outcome":NOT_AN_ORDER,
    }
    if aligned["status"]!= "OFFICIAL_SESSION_EVIDENCE_WINDOW_ONLY":
        for h in horizons:
            out[f"exit_Tplus{h}" if h!=1 else "entry_Tplus1"]={
                "status":MISSING_COVERAGE,
                "actual_fill":False,"quoted_execution_price":None}
        return out
    index={}
    for s in securities:
        if s.market != market or s.stock_id!=stock_id:
            raise ValueError("wrong security PIT identity or mixed market")
        if s.day in index:
            raise ValueError("duplicate security/day source observations")
        index[s.day]=s
    for h in horizons:
        target=aligned["targets"][str(h)]
        leg_name="entry_Tplus1" if h==1 else f"exit_Tplus{h}"
        if target["exchange_open_day"] is None:
            out[leg_name]={"status":CENSORED,"day":None,
                           "actual_fill":False,"quoted_execution_price":None}
            continue
        day=date.fromisoformat(target["exchange_open_day"])
        source=index.get(day)
        if source is None:
            gate="REVIEW_NO_ISSUER_DAY_SOURCE"
        else:
            gate=issuer_day_gate(
                market_session=OPEN_MARKET,
                special_status=source.special_status,
                quote_state=source.quote_state,
                ordinary_share_pit_verified=source.ordinary_share_pit_verified,
                # Publication DAY is not sufficient: a 13:40 notice cannot
                # justify a 09:00 order. No verified exact order-time cutoff
                # exists for this fictional QA; fail closed.
                status_published_before_order=False,
                order_price_limit_settlement_verified=source.constraints_verified,
            )
        out[leg_name]={
            "status":gate,"day":day.isoformat(),
            "actual_fill":False,"quoted_execution_price":None,
            "unfilled_exit_remains_pending":h!=1,
            "shifted_to_next_valid_stock_K":False,
            "is_source_future_to_original_T":True,
        }
    return out

def fictional_fixture() -> dict[str,bytes]:
    """Both example venue sessions and issuer states are LITERALLY INVENTED."""
    T=date(2024,1,5)
    from zoneinfo import ZoneInfo
    tz=ZoneInfo("Asia/Taipei")
    publication=datetime(2024,1,4,8,0,tzinfo=tz)
    cutoff=datetime(2024,1,5,13,30,tzinfo=tz)
    states={
        "2024-01-05":"OPEN","2024-01-06":"CLOSED",
        "2024-01-07":"CLOSED","2024-01-08":"OPEN",
        "2024-01-09":"OPEN","2024-01-10":"OPEN",
        "2024-01-11":"OPEN","2024-01-12":"OPEN",
    }
    cal=tuple(VenueSession("TPEX",date.fromisoformat(day),state,
                           publication,"SYNTHETIC_HYPOTHETICAL_CALENDAR",True)
              for day,state in sorted(states.items()))
    ds=(
        StockDay("SYNTH","TPEX",date(2024,1,8),PERIODIC,UNPRICED,
                 "SYNTHETIC_RESTRICTED_WITH_NO_PRICE",publication),
        StockDay("SYNTH","TPEX",date(2024,1,10),STOPPED,NO_QUOTE,
                 "SYNTHETIC_EXPLICIT_STOP",publication),
        StockDay("SYNTH","TPEX",date(2024,1,12),UNKNOWN_STATUS,PRICE,
                 "SYNTHETIC_QUOTED_BUT_STATUS_UNKNOWN",publication),
    )
    out=opportunity(event_T=T,market="TPEX",stock_id="SYNTH",
                    sessions=cal,securities=ds,event_decision_at=cutoff)
    if (out["entry_Tplus1"]["day"]!="2024-01-08" or
        out["exit_Tplus3"]["day"]!="2024-01-10" or
        out["exit_Tplus5"]["day"]!="2024-01-12" or
        out["entry_Tplus1"]["status"]!="REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC" or
        out["exit_Tplus3"]["status"]!="DENY_CONFIRMED_STOCK_STOPPED" or
        out["exit_Tplus5"]["status"]!="REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL" or
        out["actual_broker_fills"]!=0 or out["realized_pnl"] is not None):
        raise ValueError("Original synthetic scenario stopped/unpriced/unknown leg classification changed")
    manifest={
        "schema":SCHEMA,
        "source_is_completely_synthetic_and_not_a_TPEX_fact":True,
        "number_of_fictional_calendar_dates":len(cal),
        "fictional_closed_dates":["2024-01-06","2024-01-07"],
        "fictional_target_Tplus1":out["entry_Tplus1"]["day"],
        "fictional_target_Tplus3":out["exit_Tplus3"]["day"],
        "fictional_target_Tplus5":out["exit_Tplus5"]["day"],
        "fictional_Tplus1_has_no_quoted_trade_price":True,
        "fictional_Tplus3_stock_halt_does_not_roll_exit_forward":True,
        "fictional_Tplus5_special_status_absence_is_not_normal":True,
        "real_market_calendar_verified":False,
        "real_historic_issuer_PIT_and_publication_proven":False,
        "real_order_fills_verified":False,
        "full_2006_2025_market_ordinary_share_universe_verified":False,
        "recomputes_original_2232_volume_events":False,
        "requires_independently_licensed_original_sources_before_real_use":True,
        "result_sha256":sha(canon(out)),
    }
    return {"fictional_session_aligned_Tplus1_Tplus3_Tplus5.json":canon(out),
            "manifest.json":canon(manifest),
            "quality_gate.json":canon({"status":"STOP_REVIEW_REQUIRED",
                "synthetic_tests_only":True,
                "real_trade_execution_authorized":False,
                "profit_claim_supported":False})}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    results=fictional_fixture()
    if a.verify:
        for name,blob in results.items():
            f=a.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=blob:
                raise ValueError("independent fictional session QA bytes mismatch: "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,blob in results.items():(a.out/name).write_bytes(blob)
    q=json.loads(results["fictional_session_aligned_Tplus1_Tplus3_Tplus5.json"])
    print(json.dumps({"status":"STOP_REVIEW_REQUIRED",
        "actual_broker_fills":0,"original_sources_used":0,
        "Tplus1":q["entry_Tplus1"],"Tplus3":q["exit_Tplus3"],
        "Tplus5":q["exit_Tplus5"],"verified":a.verify},
        sort_keys=True,ensure_ascii=False))

if __name__=="__main__":
    main()
