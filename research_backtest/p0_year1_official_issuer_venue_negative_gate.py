"""P0 source-only, negative-exclusive as-of venue lifecycle gate.

Dated official events permit explicitly rejecting impossible venue dates. They DO NOT
supply complete point-in-time ordinary-share issuer IDs or prove positive eligibility.
Raw FinMind 2023-26 source histories include cross-board and code/name changes.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date

TWSE_NEW = "https://www.twse.com.tw/zh/focus/newly.html"
TWSE_DELIST = "https://www.twse.com.tw/company/suspendListingCsvAndHtml?lang=zh&type=html"
TWSE_6423 = ("https://wwwc.twse.com.tw/staticFiles/news/news/tsecnews/"
             "8a8216d69a3d6cf9019bc625f80f075e.pdf")
TPEX_8183 = ("https://dsp.tpex.org.tw/web/announcement/announcement_detail.php"
             "?content_file=MTE1MDAwNTQxMzEuaHRtbA%3D%3D"
             "&content_number=MTE1MDAwNTQxMzE%3D")


@dataclass(frozen=True)
class VenueEvent:
    code: str
    venue: str
    kind: str
    effective: str
    name: str
    official_source: str


# Pin exact official point-event claims, NOT an all-market census. Other official
# TWSE ex-post terminal events belong in the private 265-record OGD #11543 ledger.
EVIDENCE = (
    VenueEvent("5236", "TWSE", "NEW_LISTING", "2026-07-16", "凌陽創新", TWSE_NEW),
    VenueEvent("8908", "TWSE", "NEW_LISTING", "2026-10-16", "欣雄", TWSE_NEW),
    VenueEvent("6467", "TWSE", "NEW_LISTING", "2026-10-20", "泰合", TWSE_NEW),
    VenueEvent("3454", "TWSE", "DELIST", "2026-03-27", "晶睿", TWSE_DELIST),
    VenueEvent("6423", "TWSE", "DELIST", "2026-01-22", "億而得-創", TWSE_6423),
    VenueEvent("6423", "TPEX", "NEW_LISTING", "2026-01-22", "億而得", TWSE_6423),
    VenueEvent("6806", "TWSE", "DELIST", "2026-06-23", "森崴能源", TWSE_DELIST),
    VenueEvent("2867", "TWSE", "DELIST", "2026-09-01", "三商壽", TWSE_DELIST),
    VenueEvent("8183", "TPEX", "SUSPEND", "2026-09-23", "精星", TPEX_8183),
    VenueEvent("8183", "TPEX", "DELIST", "2026-10-01", "精星", TPEX_8183),
)


def source_venue_verdict(code: str, venue: str, asof: str,
                         events: tuple[VenueEvent, ...] = EVIDENCE) -> str:
    """Negative gate only: NEVER returns 'verified tradable ordinary stock'.

    An old delisting row must be reconciled to the SAME legal issuer/episode;
    ticker-only join is not proof because codes and company names can change.
    """
    date.fromisoformat(asof)
    if venue not in ("TWSE", "TPEX"):
        raise ValueError("Unsupported exchange")
    matches = [x for x in events if x.code == code and x.venue == venue]
    for event in matches:
        date.fromisoformat(event.effective)
    first = [x.effective for x in matches if x.kind == "NEW_LISTING"]
    ended = [x.effective for x in matches if x.kind == "DELIST"]
    halted = [x.effective for x in matches if x.kind == "SUSPEND"]
    if first and asof < min(first):
        return "NOT_THAT_VENUE_BEFORE_DATED_OFFICIAL_ENTRY"
    if ended and asof >= min(ended):
        return "REPORTED_OFFICIAL_VENUE_EXIT_REENTRY_IDENTITY_NEEDS_REVIEW"
    if halted and asof >= min(halted):
        return "OFFICIAL_VENUE_SUSPENSION_BEFORE_RESTART_NEEDS_REVIEW"
    return "PIT_ORDINARY_ISSUER_DAY_NOT_VERIFIED"


def asof_ordinary_eligibility(code: str, venue: str, asof: str) -> bool:
    """Explicit fail-closed: lifecycle events never authorize a trading row."""
    source_venue_verdict(code, venue, asof)
    return False


def official_roc_to_iso(raw: str) -> str:
    """Translate original TWSE OGD #11543 dates without losing evidence day."""
    fields = raw.split("/")
    if len(fields) != 3:
        raise ValueError("Invalid official ROC date")
    return date(int(fields[0]) + 1911, int(fields[1]), int(fields[2])).isoformat()


def volume_scope_gate(official_narrow: int, official_inclusive: int,
                      provider_volume: int) -> str:
    """Do not infer a universal adjustment from one-day quote scope evidence."""
    if min(official_narrow, official_inclusive, provider_volume) < 0:
        raise ValueError("Negative share counts are invalid")
    if official_inclusive < official_narrow:
        return "OFFICIAL_SOURCE_CONTRACT_CONTRADICTION_REVIEW"
    if provider_volume == official_inclusive:
        return "ONE_DAY_FULL_REPORT_MATCH_NOT_HISTORICAL_CONTRACT_PROOF"
    return "SOURCE_SCOPE_MISMATCH_REQUIRES_DATED_VENUE_CONTRACT"


P0_FORMAL_BACKTEST_GATE = "STOP_REVIEW_REQUIRED"
