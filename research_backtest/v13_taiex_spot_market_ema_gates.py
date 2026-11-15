"""Research-only Taiwan weighted PRICE-index EMA5/10/20 market gates.

This deliberately rejects FinMind TaiwanStockTotalReturnIndex (dividend-
reinvested), which cannot substitute for the user's actual TAIEX screen.
Input must be independently verified TWSE spot *price* index archive(s) with
original-byte SHA and independently validated exchange session dates.
No network, secrets, order placement, forward fill, production integrations,
or claims of 2022–26 verified price-index coverage are provided here.
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from collections import defaultdict
from datetime import date
from typing import Iterable, Mapping, Sequence

SOURCE_KIND = "TWSE_TAIEX_SPOT_PRICE_OGD11755"
MAIN_FILTERS = ("M0_UNRESTRICTED", "M1_TAIEX_GT_EMA5",
                "M2_TAIEX_GT_EMA10", "M3_TAIEX_GT_EMA20")
PERIODS = (5, 10, 20)
MIN_CONSECUTIVE_INDEX_SESSIONS = 60
RESEARCH_STATE = "EXPLORATORY_ONLY_NO_HISTORIC_ISSUER_PIT_OR_EXECUTION_VALIDATION"


def _day(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Missing source session date")
    s = value.strip()
    match = re.fullmatch(r"(\d{3,4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if not match:
        match = re.fullmatch(r"(\d{3,4})(\d{2})(\d{2})", s)
    if not match:
        raise ValueError("Unsupported or ambiguous source day")
    y, m, d = map(int, match.groups())
    if y < 1911:
        y += 1911
    if not 1990 <= y <= 2035:
        raise ValueError("Date outside supported official research era")
    return date(y, m, d).isoformat()


def parse_twse_price_index_csv(original_raw: bytes, expected_sha256: str,
                               *, source_kind: str = SOURCE_KIND) -> list[dict]:
    """Validate bytes and *price-index* source schema; not an index return.

    This accepts only the explicitly identified 11755 resource whose columns
    are 日期 and 收盤指數. It will NOT parse the superficially similar
    total-return index dataset. SHA must come from owner's independent
    immutable source manifest, not computed after observing study outcomes.
    """
    if source_kind != SOURCE_KIND:
        raise ValueError("Wrong source: total-return index is forbidden")
    if not isinstance(original_raw, bytes) or not original_raw:
        raise ValueError("Missing original government price-index bytes")
    if not isinstance(expected_sha256, str) or not re.fullmatch(
            r"[a-f0-9]{64}", expected_sha256):
        raise ValueError("Missing verified original source digest")
    if hashlib.sha256(original_raw).hexdigest() != expected_sha256:
        raise ValueError("Original price-index SHA mismatch")
    try:
        content = original_raw.decode("utf-8-sig")
    except UnicodeError as e:
        raise ValueError("Original official CSV is not UTF-8") from e
    if "<html" in content[:1024].lower():
        raise ValueError("HTML is not price-index CSV")
    rows = list(csv.reader(io.StringIO(content)))
    header_i = -1
    date_i = close_i = None
    for i, record in enumerate(rows[:12]):
        names = [x.strip() for x in record]
        if names.count("日期") == 1 and names.count("收盤指數") == 1:
            header_i = i
            date_i = names.index("日期")
            close_i = names.index("收盤指數")
            break
    if header_i < 0 or date_i == close_i:
        raise ValueError("Verified TAIEX spot-price column schema absent")
    found = {}
    for record in rows[header_i + 1:]:
        if not record or not any(str(x).strip() for x in record):
            continue
        if max(date_i, close_i) >= len(record):
            raise ValueError("Truncated official index row")
        d = _day(record[date_i])
        try:
            cl = float(record[close_i].replace(",", "").strip())
        except (ValueError, TypeError) as e:
            raise ValueError("Invalid index spot price") from e
        if not math.isfinite(cl) or cl <= 0 or d in found:
            raise ValueError("Duplicate day, nonpositive or invalid spot index close")
        found[d] = cl
    if not found:
        raise ValueError("No dated index source rows")
    return [{"date": d, "close": found[d], "kind": SOURCE_KIND}
            for d in sorted(found)]


def merge_verified_spot_segments(segments: Sequence[tuple[bytes, str]]) -> list[dict]:
    """Merge fully SHA-verified original official monthly CSV segments.

    All duplicates must agree bit-for-bit numerically; conflicts are invalid,
    not arbitrarily resolved by choosing the newest version.
    """
    if not segments:
        raise ValueError("No independently verified source segment")
    combined = {}
    for raw, sha in segments:
        for row in parse_twse_price_index_csv(raw, sha):
            day, cl = row["date"], row["close"]
            if day in combined and combined[day] != cl:
                raise ValueError("Conflicting original official index day")
            combined[day] = cl
    return [{"date": d, "close": combined[d], "kind": SOURCE_KIND}
            for d in sorted(combined)]


def price_ema_flags_by_session(
    verified_spot_rows: Sequence[Mapping],
    independently_verified_sessions: Sequence[str],
    *,
    min_warmup: int = MIN_CONSECUTIVE_INDEX_SESSIONS
) -> dict[str, dict]:
    """Build as-of-T flags, reset on any missing verified market session.

    Sessions MUST be independently validated by caller: index observations
    cannot alone establish an official market holiday. No carry-forward and
    no using T+1 close to judge T. Index EWMA starts from an SMA seed for
    each N. M0 accepts all original events, even when market flags UNKNOWN.
    """
    if min_warmup < 20:
        raise ValueError("EMA20 needs at least 20 price-index observations")
    sessions = list(independently_verified_sessions)
    if not sessions or any(_day(d) != d for d in sessions) or             sessions != sorted(set(sessions)):
        raise ValueError("Independent session evidence absent/invalid")
    allowed = set(sessions)
    price = {}
    for row in verified_spot_rows:
        if row.get("kind") != SOURCE_KIND:
            raise ValueError("Cannot relabel total return to spot price")
        d = row.get("date")
        if d not in allowed or d in price:
            raise ValueError("Unknown, extra or duplicate official session")
        try:
            value = float(row.get("close"))
        except (TypeError, ValueError) as e:
            raise ValueError("Invalid index close") from e
        if value <= 0 or not math.isfinite(value):
            raise ValueError("Nonfinite/zero index close")
        price[d] = value
    ema = {n: None for n in PERIODS}
    initial = {n: 0.0 for n in PERIODS}
    count = 0
    output = {}
    for d in sessions:
        close = price.get(d)
        if close is None:
            count = 0
            ema = {n: None for n in PERIODS}
            initial = {n: 0.0 for n in PERIODS}
            reason = "UNKNOWN_T_PRICE_GAP_OR_MISSING"
            flags = (None, None, None)
        else:
            count += 1
            for n in PERIODS:
                if count <= n:
                    initial[n] += close
                    if count == n:
                        ema[n] = initial[n] / n
                else:
                    ema[n] = (2.0 / (n + 1.0))*close + (1.0 - 2.0/(n+1.0))*ema[n]
            if count < min_warmup:
                reason = "UNKNOWN_INSUFFICIENT_CONTIGUOUS_WARMUP"
                flags = (None, None, None)
            else:
                reason = "VERIFIED_T_SPOT_INDEX_EMA_FOR_EXPLORATION"
                flags = tuple(close > ema[n] for n in PERIODS)
        output[d] = {
            "date": d, "close": close,
            "ema5": ema[5] if reason.startswith("VERIFIED_") else None,
            "ema10": ema[10] if reason.startswith("VERIFIED_") else None,
            "ema20": ema[20] if reason.startswith("VERIFIED_") else None,
            "contiguous_index_sessions": count,
            "market_data_state": reason,
            MAIN_FILTERS[0]: True,
            MAIN_FILTERS[1]: flags[0],
            MAIN_FILTERS[2]: flags[1],
            MAIN_FILTERS[3]: flags[2],
            "investable": False,
        }
    return output


def flags_for_signal_t(t_day: str, by_session: Mapping[str, dict]) -> dict:
    """One T date only; missing T is UNKNOWN, never false or inferred flat."""
    if _day(t_day) != t_day:
        raise ValueError("Signal T date must be ISO")
    if t_day in by_session:
        return by_session[t_day]
    return {
        "date": t_day, "close": None, "ema5": None, "ema10": None,
        "ema20": None, "contiguous_index_sessions": 0,
        "market_data_state": "UNKNOWN_T_NOT_IN_VERIFIED_INDEX_SESSIONS",
        MAIN_FILTERS[0]: True,
        MAIN_FILTERS[1]: None, MAIN_FILTERS[2]: None, MAIN_FILTERS[3]: None,
        "investable": False,
    }


def audit_all_exit_modes_by_market(
    scenario_rows: Iterable[Mapping], by_session: Mapping[str, dict],
    *,
    accepted_main: Sequence[str] = (
        "E0_EMA5", "E0_EMA10", "E1_EMA5", "E1_EMA10",
        "E2_EMA5", "E2_EMA10", "E3_EMA5", "E3_EMA10", "E4_NONE"
    ),
) -> dict:
    """Aggregate already simulated same entry/R0/exit per 4 market subsets.

    Market gating selects signals; it does not rewrite their exits. Keeps
    unentered/invalid/target-ineligible/right-censored cases in denominator.
    Returned mean_R is **only the simulated completed subset**, labeled to
    prevent interpreting it as expected return across all original events.
    """
    allowed = set(accepted_main)
    if not allowed or len(allowed) != len(accepted_main):
        raise ValueError("Duplicate or missing main policy names")
    stats = defaultdict(lambda: {
        "source_scenario_rows": 0, "accepted_rows": 0, "unknown_market_rows": 0,
        "completed_exits": 0, "sum_completed_net_R": 0.0,
        "right_censored": 0, "no_entry": 0,
        "invalid_or_no_target": 0, "other_noncompleted": 0,
    })
    for r in scenario_rows:
        mode, t_day = r.get("mode"), r.get("date")
        if mode not in allowed:
            continue
        if not isinstance(t_day, str):
            raise ValueError("Missing signal T")
        s = flags_for_signal_t(t_day, by_session)
        state = str(r.get("status"))
        for gate in MAIN_FILTERS:
            item = stats[(mode, gate)]
            item["source_scenario_rows"] += 1
            verdict = s[gate]
            if verdict is None:
                item["unknown_market_rows"] += 1
                continue
            if not verdict:
                continue
            item["accepted_rows"] += 1
            if state == "SIMULATED_EXIT":
                v = r.get("net_R")
                if v is None or not math.isfinite(float(v)):
                    raise ValueError("Completed simulated exit needs finite net R")
                item["sum_completed_net_R"] += float(v)
                item["completed_exits"] += 1
            elif state == "RIGHT_CENSORED":
                item["right_censored"] += 1
            elif state == "NO_ENTRY":
                item["no_entry"] += 1
            elif state in {"INVALID_STRUCTURE", "INELIGIBLE_TARGET"}:
                item["invalid_or_no_target"] += 1
            else:
                item["other_noncompleted"] += 1
    result = {}
    for (mode, gate), x in sorted(stats.items()):
        n = x["completed_exits"]
        result[f"{mode}:{gate}"] = {
            **x,
            "completed_only_mean_net_R_EXPLORATORY": (
                x["sum_completed_net_R"] / n if n else None
            ),
            "all_signal_unconditional_expected_R": None,
            "realized_portfolio_return": None,
            "market_filter_is_asof_T": True,
        }
    return {
        "source_kind_required": SOURCE_KIND, "main_filters": MAIN_FILTERS,
        "sample_comparability_warning": "GATED_COHORTS_NESTED_NOT_INDEPENDENT",
        "source_price_index_and_sessions_must_be_independently_verified": True,
        "exploratory_only": True, "by_policy_gate": result,
    }
