"""Pure V1.3 historical study date-coverage and 11-mode cardinality gates.

Research-only provenance contract. Not provider access or a portfolio.
Separates source warmup from T signal observation years and prevents
2025/11/13 overlap with the frozen recent cohort.
"""
from __future__ import annotations
from datetime import date
from collections import defaultdict
from typing import Iterable, Mapping

MAIN_MODES=(
    "E0_EMA5","E0_EMA10","E1_EMA5","E1_EMA10",
    "E2_EMA5","E2_EMA10","E3_EMA5","E3_EMA10","E4_NONE"
)
ABLATION_MODES=("E3_LEGACY_EMA5","E3_LEGACY_EMA10")
ALL_MODES=frozenset(MAIN_MODES+ABLATION_MODES)
OBS_WINDOWS=(
    ("2022","2022-01-01","2023-01-01"),
    ("2023","2023-01-01","2024-01-01"),
    ("2024","2024-01-01","2025-01-01"),
    ("2025_pre_11_13","2025-01-01","2025-11-13"),
    ("2025_11_13_to_2026_11_13","2025-11-13","2026-11-14")
)
EXPECTED_SOURCE_EVENTS={
    "2022":27779,
    "2023":34163,
    "2024":34101,
    "2025_pre_11_13":30108,
    "2025_11_13_to_2026_11_13":44883,
}

def signal_cohort(day: str) -> str|None:
    """A T-signal belongs to at most one non-overlapping study window."""
    try:
        d=date.fromisoformat(day)
    except (ValueError,TypeError) as e:
        raise ValueError("Not an ISO day") from e
    matching=[name for name,a,b in OBS_WINDOWS if date.fromisoformat(a)<=d<date.fromisoformat(b)]
    if len(matching)>1:
        raise AssertionError("Signal cohort windows overlap")
    return matching[0] if matching else None

def verify_research_coverage(rows: Iterable[Mapping], *, cohort: str,
                             enforce_frozen_count: bool=False) -> dict:
    """Verify already-derived independent research (code,T,policy) keys.

    Missing T rows or one of the eleven modes fails closed. This is not a
    historical ordinary-stock PIT or securities execution certification.
    """
    if cohort not in EXPECTED_SOURCE_EVENTS:
        raise ValueError("Unregistered signal cohort")
    event_modes=defaultdict(set)
    for row in rows:
        code=row.get("code");day=row.get("date");mode=row.get("mode")
        if not isinstance(code,str) or not code.strip() or not isinstance(day,str):
            raise ValueError("Invalid T event key")
        if signal_cohort(day)!=cohort:
            raise ValueError("Signal is outside requested cohort")
        if mode not in ALL_MODES:
            raise ValueError("Unregistered study policy")
        key=(day,code)
        if mode in event_modes[key]:
            raise ValueError("Duplicate code/T/mode")
        event_modes[key].add(mode)
    missing=[key for key,modes in event_modes.items() if modes!=ALL_MODES]
    if missing:
        raise ValueError(f"{len(missing)} signals lack all 11 policy variants")
    if enforce_frozen_count and len(event_modes)!=EXPECTED_SOURCE_EVENTS[cohort]:
        raise ValueError("Historical frozen cohort count mismatch")
    return {"cohort":cohort,"signal_events":len(event_modes),
            "policy_modes":len(ALL_MODES),"derived_scenarios":11*len(event_modes),
            "historic_issuer_PIT_verified":False,"simulation_only":True}
