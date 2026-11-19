"""V1.3 research-only dated industry feature join.

Never treat a current issuer/sector snapshot as point-in-time (PIT) history.
Requires verified, contemporaneously published issuer-sector *intervals* and
61 contiguous same-venue prior sessions for turnover heat. Everything else
remains UNKNOWN, not False or a zero-return event.

Not a provider client, a strategy selector, or an official acceptance gate.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
import re
from typing import Mapping, Sequence
from research_backtest.v13_asof_sector_turnover_heat_contract import (
    asof_tminus1_sector_heat, UNKNOWN as HEAT_UNKNOWN,
)
from research_backtest.v13_official_sector_pit_denominator_quality_gate import (
    sector_snapshot_timegate,
)


@dataclass(frozen=True)
class DatedIndustryEvidence:
    code: str
    venue: str
    sector: str
    valid_from: str
    valid_until: str
    published_on: str
    source_url: str
    source_sha256: str
    independently_verified: bool = False


def _day(text: str) -> date:
    if not isinstance(text, str) or len(text) != 10:
        raise ValueError("Canonical YYYY-MM-DD required")
    d = date.fromisoformat(text)
    if d.isoformat() != text:
        raise ValueError("Canonical YYYY-MM-DD required")
    return d


def _base(code: str, t_day: str) -> dict:
    return {
        "code": code, "date": t_day,
        "industry": None, "venue": None, "sector_heat_state": None,
        "state": "UNKNOWN_NO_HISTORIC_SECTOR_PIT",
        "asof_date": None, "proof_source_sha256": None,
        "research_only": True, "market_formal_gate_passed": False,
        "industry_full_history_accepted": False,
        "fixed_capital_strategy_verified": False,
    }


def join_dated_sector_heat(
    *, code: str, signal_date: str, official_sessions: Sequence[str],
    evidence: Sequence[DatedIndustryEvidence], sector_shares: Mapping[str, float],
    min_constituents: int = 5, observed_constituents: int = 5,
    coverage_stable: bool = False,
) -> dict:
    """Produce an exploratory sector label/heat with strict signal-time clocks.

    official_sessions is externally verified calendar, NOT event-derived
    union-of-selected-symbol days. Shares are same-venue *source-pool*
    sector turnover percentages for all sessions; never same-day T shares.

    Independent verification of an interval is supplied by separate
    source/provenance QA, not inferred by this function. It cannot certify
    original issuer PIT or official market-wide daily sector denominators.
    """
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{4}", code):
        raise ValueError("Exact four-digit ordinary-stock candidate ID required")
    t = _day(signal_date)
    dates = list(official_sessions)
    if not dates or dates != sorted(set(dates)) or signal_date not in dates:
        return {**_base(code, signal_date), "state": "UNKNOWN_CALENDAR_NOT_ALIGNED"}
    for day in dates:
        _day(day)
    ti = dates.index(signal_date)
    if ti < 1:
        return {**_base(code, signal_date), "state": "UNKNOWN_PRIOR_SESSION_MISSING"}
    prior_day = dates[ti - 1]
    prior = _day(prior_day)
    result = _base(code, signal_date)
    result["asof_date"] = prior_day
    matches = []
    for ev in evidence:
        if not isinstance(ev, DatedIndustryEvidence) or ev.code != code:
            continue
        begin = _day(ev.valid_from)
        end = _day(ev.valid_until)
        published = _day(ev.published_on)
        if not (begin <= end and published <= end):
            raise ValueError("Impossible issuer category interval")
        if ev.venue not in ("TWSE", "TPEX") or not ev.sector.strip():
            raise ValueError("Unsupported venue or empty sector")
        if not re.fullmatch(r"[0-9a-f]{64}", ev.source_sha256) or not ev.source_url.startswith("https://"):
            raise ValueError("Source SHA256 and provenance URL required")
        if not (ev.independently_verified and begin <= prior <= end and published <= prior):
            continue
        sector_check = sector_snapshot_timegate(code, prior_day, ev.sector)
        if sector_check["status"] == "KNOWN_PRE_EFFECTIVE_SNAPSHOT_MISCLASSIFICATION":
            return {**result, "state": "UNKNOWN_KNOWN_SECTOR_SNAPSHOT_CONTRADICTION"}
        matches.append(ev)
    # Contradicting or overlapping same-date certified segments => UNKNOWN.
    if len(matches) != 1:
        return {**result, "state": (
            "UNKNOWN_CONFLICTING_INDUSTRY_PROOFS" if matches
            else "UNKNOWN_NO_HISTORIC_SECTOR_PIT")}
    ev = matches[0]
    result.update({
        "industry": ev.sector, "venue": ev.venue,
        "proof_source_sha256": ev.source_sha256,
        "state": "EXPLORATORY_DATED_SECTOR_LABEL_ONLY",
    })
    # A T-1 sector label may be available while valid 61-session turnover
    # baseline still isn't. Do not silently forward-fill any missing day.
    share_series = [sector_shares.get(s) for s in dates]
    heat = asof_tminus1_sector_heat(
        share_series, ti, min_sector_constituents=min_constituents,
        observed_constituents=observed_constituents,
        stable_source_coverage=coverage_stable,
    )
    if heat["state"] == HEAT_UNKNOWN:
        return result
    result["sector_heat_state"] = heat["state"]
    result["state"] = "EXPLORATORY_DATED_SECTOR_AND_TMINUS1_HEAT"
    return result
