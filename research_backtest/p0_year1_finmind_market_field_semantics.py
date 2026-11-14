"""P0 source-only semantics of FinMind daily quote, especially emerging markets.

Official provider docs:
https://finmind.github.io/tutor/TaiwanMarket/Technical/
Emerging open represents previous day's average, not an actual opening trade.
Retrospective FinMind Info date does not prove PIT issuer identity.
"""
from __future__ import annotations
from decimal import Decimal, InvalidOperation

NO_QUOTE_ACTIVITY = "NO_ANNOUNCED_DAILY_PRICE_ACTIVITY"
NO_QUOTE_NO_ACTIVITY = "NO_ANNOUNCED_DAILY_PRICE_NO_ACTIVITY"
EMERGING_PREV_AVG = "EMERGING_PREVIOUS_AVG_OUTSIDE_RANGE_ASSOCIATION"
EMERGING_PREV_AVG_NO_QUOTE = "EMERGING_PREVIOUS_AVG_NO_DAILY_QUOTE_ASSOCIATION"
STANDARD_CANDIDATE = "STANDARD_CANDIDATE_BAR_PIT_UNVERIFIED"
UNRESOLVED_OPEN = "UNRESOLVED_OPEN_OUTSIDE_RANGE"
UNRESOLVED_HLC = "UNRESOLVED_HIGH_LOW_CLOSE_CONTRADICTION"
UNRESOLVED_PARTIAL = "UNRESOLVED_PARTIAL_OR_NO_TRADE"
UNRESOLVED_INVALID = "UNRESOLVED_SOURCE_NUMERIC_INVALID"
P0_GATE = "STOP_REVIEW_REQUIRED"


def amount(row: dict, name: str) -> Decimal:
    try:
        value=Decimal(str(row[name]))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError("Source daily OHLCV schema invalid") from exc
    if not value.is_finite():
        raise ValueError("Source daily amount nonfinite")
    return value


def classify_daily_quote(row:dict, emerging_expost_end:str|None) -> str:
    """Classify source field semantics, never certify ordinary issuer tradability."""
    o,h,l,c=(amount(row,k) for k in ("open","max","min","close"))
    v,m=(amount(row,k) for k in ("Trading_Volume","Trading_money"))
    day=row["date"]
    if not isinstance(day,str) or len(day)!=10:
        raise ValueError("Source date invalid")
    ex_post=bool(emerging_expost_end and day<=emerging_expost_end)
    if min(o,h,l,c,v,m)<0:
        return UNRESOLVED_INVALID
    if o==h==l==c==0:
        return NO_QUOTE_ACTIVITY if v>0 or m>0 else NO_QUOTE_NO_ACTIVITY
    if o>0 and h==l==c==0 and v==m==0 and ex_post:
        return EMERGING_PREV_AVG_NO_QUOTE
    if min(o,h,l,c)>0 and v>0 and m>0:
        if h<max(h,l,c) or l>min(h,l,c):
            return UNRESOLVED_HLC
        if not l<=o<=h:
            return EMERGING_PREV_AVG if ex_post else UNRESOLVED_OPEN
        return STANDARD_CANDIDATE
    return UNRESOLVED_PARTIAL


def qualifies_as_verified_twse_tpex_ordinary_bar(row:dict, emerging_expost_end:str|None) -> bool:
    """Deliberately fail closed: field-valid source bar is not historic PIT proof."""
    classify_daily_quote(row,emerging_expost_end)
    return False


def price_is_announced_for_market_ohlc(row:dict, emerging_expost_end:str|None) -> bool:
    """Only whether all four daily prices are positive, NOT historic venue eligibility."""
    label=classify_daily_quote(row, emerging_expost_end)
    return label in (STANDARD_CANDIDATE, EMERGING_PREV_AVG, UNRESOLVED_OPEN, UNRESOLVED_HLC)
