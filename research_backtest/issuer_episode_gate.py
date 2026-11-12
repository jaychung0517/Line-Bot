"""Fail-closed, offline historical issuer/episode eligibility; NOT market evidence.

Security codes and current names are never sufficient to establish PIT identity.
"""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Episode:
    code: str
    issuer_id: str | None
    market: str
    start: date
    end: date | None  # exclusive: first day security is NOT listed on this venue
    evidence_known_at: date | None
    issuer_identity_verified: bool = False
    ordinary_share_verified: bool = False
    session_verified: bool = False
    corporate_actions_verified: bool = False
    source_rights_verified: bool = False
    board: str = "UNKNOWN"


@dataclass(frozen=True)
class Investor:
    innovation_qualified: bool | None = None
    risk_notice_signed_at: date | None = None


def eligible_at(episode: Episode, trade_date: date, investor: Investor) -> tuple[bool, tuple[str, ...]]:
    """Require independently evidenced issuer, dated listing episode and tradability.

    Unknown facts fail closed. 2025-01-06 changes Innovation Board investor
    eligibility only; it does not establish PIT board membership or OHLCV.
    """
    reasons = []
    if not episode.code or not episode.issuer_id or not episode.issuer_identity_verified:
        reasons.append("ISSUER_ID_NOT_VERIFIED")
    if episode.market not in {"TWSE", "TPEX"}:
        reasons.append("MARKET_NOT_VERIFIED")
    if trade_date < episode.start or (episode.end is not None and trade_date >= episode.end):
        reasons.append("OUTSIDE_LISTING_EPISODE")
    if episode.evidence_known_at is None or episode.evidence_known_at > trade_date:
        reasons.append("PIT_EVIDENCE_NOT_KNOWN")
    if not episode.ordinary_share_verified:
        reasons.append("SECURITY_TYPE_NOT_VERIFIED")
    if not episode.session_verified:
        reasons.append("SESSION_NOT_VERIFIED")
    if not episode.corporate_actions_verified:
        reasons.append("CORPORATE_ACTIONS_NOT_VERIFIED")
    if not episode.source_rights_verified:
        reasons.append("SOURCE_RIGHTS_NOT_VERIFIED")
    if episode.board == "INNOVATION":
        if trade_date < date(2025, 1, 6):
            if investor.innovation_qualified is not True:
                reasons.append("QUALIFIED_INVESTOR_NOT_VERIFIED")
            # This isolated research strategy models an individual cash investor.
            # In the historical qualified-investor regime, a natural person
            # needed the first-buy risk disclosure as well as qualification.
            # Institutions require separately evidenced exemptions; fail closed.
            if investor.risk_notice_signed_at is None or investor.risk_notice_signed_at > trade_date:
                reasons.append("RISK_NOTICE_NOT_VERIFIED")
        elif investor.risk_notice_signed_at is None or investor.risk_notice_signed_at > trade_date:
            reasons.append("RISK_NOTICE_NOT_VERIFIED")
    elif episode.board != "MAIN":
        reasons.append("BOARD_AT_DATE_NOT_VERIFIED")
    return (not reasons, tuple(reasons))
