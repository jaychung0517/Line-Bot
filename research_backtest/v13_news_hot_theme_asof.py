"""V1.3 research-only, dated news-theme gate; no provider calls or trades.

A news report about a hot industry is a dated HYPOTHESIS, NOT proof that a
specific issuer historically belonged to that theme, nor proof of alpha.
Year-end popular-sector surveys cannot be assigned to Jan 1 of that year.

For a signal formed on session T, evidence must have been published before
T-1 (one additional completed market-session lag). The known publication
calendar DATE is used conservatively; intraday timestamps are not assumed.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import csv
import re
from typing import Sequence
from urllib.parse import urlparse

ALLOWED_EVIDENCE = frozenset((
    "market_interest", "reported_theme", "industry_outlook", "negative_correction"))
NEWS_HOT_RESEARCH_ONLY = True


@dataclass(frozen=True)
class NewsEvidence:
    news_id: str
    published_date: str
    year: int
    theme_id: str
    source: str
    headline: str
    source_url: str
    evidence_type: str
    industry_detail: str


@dataclass(frozen=True)
class HistoricThemeMember:
    code: str
    theme_id: str
    valid_from: str
    valid_until: str
    published_on: str
    source_url: str
    source_sha256: str
    independently_verified: bool
    ordinary_share_pit_verified: bool


def day(x: str) -> date:
    if type(x) is not str or len(x) != 10:
        raise ValueError("Canonical YYYY-MM-DD required")
    d = date.fromisoformat(x)
    if d.isoformat() != x:
        raise ValueError("Canonical YYYY-MM-DD required")
    return d


def source_url_ok(u: str) -> bool:
    p = urlparse(u)
    return (p.scheme == "https" and bool(p.hostname) and
            p.hostname not in ("localhost",) and not p.username and not p.password)


def load_news(path: Path) -> list[NewsEvidence]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("News evidence catalog must not be empty")
    out, ids = [], set()
    for raw in rows:
        mandatory = ("news_id", "published_date", "year", "theme_id", "source",
                     "headline", "source_url", "evidence_type", "industry_detail")
        if not all(raw.get(k) for k in mandatory):
            raise ValueError("Missing dated news evidence field")
        d = day(raw["published_date"])
        if str(d.year) != raw["year"]:
            raise ValueError("News year and published_date mismatch")
        if not re.fullmatch(r"[A-Z0-9_]{3,50}", raw["theme_id"]):
            raise ValueError("Invalid stable theme ID")
        if raw["news_id"] in ids:
            raise ValueError("Duplicate news ID")
        ids.add(raw["news_id"])
        if raw["evidence_type"] not in ALLOWED_EVIDENCE or not source_url_ok(raw["source_url"]):
            raise ValueError("Unsupported news state or provenance URL")
        if raw.get("stock_membership_verified") not in ("false", "False", ""):
            raise ValueError("News alone must not certify historical issuer membership")
        if raw.get("performance_validated") not in ("false", "False", ""):
            raise ValueError("News alone must not certify return performance")
        out.append(NewsEvidence(raw["news_id"],raw["published_date"],d.year,
                                raw["theme_id"],raw["source"],raw["headline"],
                                raw["source_url"],raw["evidence_type"],
                                raw["industry_detail"]))
    return sorted(out, key=lambda a:(a.published_date,a.news_id))


def annual_catalog(news: Sequence[NewsEvidence]) -> dict[int, list[str]]:
    """Descriptive only: annual 'hot themes' are ex-post, NOT tradable Jan-1 labels."""
    out: dict[int,set[str]] = {}
    for e in news:
        if e.evidence_type != "negative_correction":
            out.setdefault(e.year,set()).add(e.theme_id)
    return {y: sorted(v) for y,v in sorted(out.items())}


def hot_news_asof(news: Sequence[NewsEvidence], signal_date: str,
                  market_sessions: Sequence[str], *, active_calendar_days: int = 126,
                  include_outlook: bool = True) -> dict:
    """Strict T-1 news hotness; only prior-known reports can flag a topic.

    A publication with unknown exact time on prior session T-1 is excluded,
    to guard late publication or post-close updates. A complete prior session
    must occur *after* publication date. No calendar gap forward-fill.
    """
    if type(active_calendar_days) is not int or not 1 <= active_calendar_days <= 366:
        raise ValueError("Active news validity must be 1..366 calendar days")
    date_t = day(signal_date)
    if any(day(x) > date_t for x in market_sessions):
        # Extra future session labels do not influence the result, but caller
        # should not ship them because they tempt future-data feature joins.
        raise ValueError("Do not pass future market sessions to a T-day gate")
    sessions = list(market_sessions)
    if sessions != sorted(set(sessions)) or signal_date not in sessions:
        return {"status":"UNKNOWN_SESSION_CALENDAR","themes":(),"news_ids":(),
                "tminus1":None,"long_term_alpha_verified":False}
    pos = sessions.index(signal_date)
    if pos == 0:
        return {"status":"UNKNOWN_PRIOR_SESSION","themes":(),"news_ids":(),
                "tminus1":None,"long_term_alpha_verified":False}
    prev = day(sessions[pos-1])
    selected=[]
    for e in news:
        pub=day(e.published_date)
        if e.evidence_type=="negative_correction":
            continue
        if e.evidence_type=="industry_outlook" and not include_outlook:
            continue
        # Conservative one full prior market-session lag.
        if pub < prev and 0 <= (prev-pub).days <= active_calendar_days:
            selected.append(e)
    themes = tuple(sorted(set(x.theme_id for x in selected)))
    return {"status":("EXPLORATORY_DATED_NEWS_THEME" if selected else "NO_RECENT_DATED_NEWS"),
            "themes":themes,"news_ids":tuple(x.news_id for x in selected),
            "tminus1":prev.isoformat(),"active_calendar_days":active_calendar_days,
            "long_term_alpha_verified":False,"historical_issuer_membership_verified":False,
            "market_ema_formal_gate_passed":False,"capital_pnl_verified":False}


def research_theme_join(*, code: str, theme_id: str, signal_date: str,
                        market_sessions: Sequence[str],
                        news: Sequence[NewsEvidence],
                        membership: Sequence[HistoricThemeMember],
                        active_calendar_days: int = 126) -> dict:
    """No implicit stock/theme affiliation based on current listings or articles.

    A positive result is EXPLORATORY only, not formally certified returns.
    Unverified sector membership always UNKNOWN, even if the theme is hot.
    """
    if not re.fullmatch(r"[0-9]{4}",code):
        raise ValueError("Four-digit candidate stock code required")
    gate = hot_news_asof(news,signal_date,market_sessions,
                         active_calendar_days=active_calendar_days)
    if gate["status"].startswith("UNKNOWN"):
        return {"status":gate["status"],"theme":theme_id,"ordinary_share_pit_verified":False}
    if theme_id not in gate["themes"]:
        return {"status":"NOT_ACTIVE_ON_SIGNAL_TMINUS1","theme":theme_id,
                "ordinary_share_pit_verified":False}
    prior = day(gate["tminus1"])
    matches=[]
    for m in membership:
        if not isinstance(m,HistoricThemeMember) or m.code!=code or m.theme_id!=theme_id:
            continue
        begin,end,pub = day(m.valid_from),day(m.valid_until),day(m.published_on)
        if begin>end or not source_url_ok(m.source_url) or not re.fullmatch(r"[0-9a-f]{64}",m.source_sha256):
            raise ValueError("Incompatible membership provenance or interval")
        if (m.independently_verified and m.ordinary_share_pit_verified and
                begin <= prior <= end and pub <= prior):
            matches.append(m)
    if len(matches)!=1:
        return {"status":("UNKNOWN_CONFLICTING_MEMBER_PROOFS" if matches else
                          "UNKNOWN_NO_VERIFIED_HISTORIC_MEMBER_INTERVAL"),
                "theme":theme_id,"ordinary_share_pit_verified":False}
    return {"status":"EXPLORATORY_NEWS_AND_MEMBER_ASOF_JOIN",
            "theme":theme_id,"news_ids":gate["news_ids"],
            "tminus1":gate["tminus1"],"ordinary_share_pit_verified":True,
            "market_ema_formal_gate_passed":False,"realized_net_percent_verified":False,
            "long_term_alpha_verified":False}