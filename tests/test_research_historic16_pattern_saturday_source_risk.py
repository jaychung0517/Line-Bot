"""Purely fabricated safety regressions: no private source and no network."""
import copy
import pytest

from research_backtest.historic16_pattern_saturday_source_risk import (
    aggregate, canonical, csv_blob, decode_csv, truth, PATTERN_ARTIFACT_ID,
    SATURDAY_ARTIFACT_ID, ORIGINAL_EVENTS, EXPECTED_SENSITIVE_EVENTS,
)
from research_backtest.historic_exit_sixteen_tminus1_controls import GROUPS


def fixtures():
    names = GROUPS[1:]
    event_rows = []
    saturday_rows = []
    pair_rows = []
    for i in range(3):
        date = f"2012-02-0{i + 1}"
        k = {"stock_id": "FICTITIOUS", "event_day": date}
        flags = {p: str(p == names[0] if i < 2 else p == names[1]) for p in names}
        event_rows.append({**k, **flags})
        saturday_rows.append({
            "stock_id": "FICTITIOUS",
            "original_frozen_event_T": date,
            "historical_venue_session_officially_verified": "False",
            "issuer_PIT_legality_and_order_fills_verified": "False",
            "no_source_prices_or_PnL_computed": "True",
            "T_on_original_source_observed_non_XTAI_saturday": str(i == 0),
            "any_candidate_horizon_date_changes": str(i == 1)
        })
        for p in ("ALL_EVENTS",) + names:
            if p != "ALL_EVENTS" and flags[p] != "True":
                continue
            pair_rows.append({
                "stock_id": "FICTITIOUS", "event_day": date,
                "group": p, "match_status": "MATCHED" if i != 2 else "NO_VALID_CONTROL"
            })
    return event_rows, saturday_rows, pair_rows, names


def test_source_risk_aggregates_without_returns_or_cherry_picking():
    e, s, pairs, names = fixtures()
    rows = aggregate(e, s, pairs, names)
    assert len(rows) == 8
    assert rows[0]["frozen_events_n"] == 3
    assert rows[0]["calendar_sensitive_n"] == 2
    assert rows[0]["invalid_weekend_T_anchor_n"] == 1
    assert rows[0]["shifted_Tplus1_3_5_candidate_date_n"] == 1
    assert rows[0]["matched_pairs_calendar_sensitive_n"] == 2
    assert rows[1]["calendar_sensitive_n"] == 2
    assert rows[2]["calendar_sensitive_n"] == 0
    assert all(r["no_calculated_profit_or_pattern_rank"] for r in rows)
    assert "pct" in rows[0]["calendar_sensitive_pct"].__class__.__name__ or rows[0]["calendar_sensitive_pct"] > 0


def test_unknown_boolean_cannot_be_assumed_false():
    with pytest.raises(ValueError, match="Unrecognized"):
        truth("UNKNOWN")
    e, s, pairs, names = fixtures()
    s[0]["issuer_PIT_legality_and_order_fills_verified"] = "UNKNOWN"
    with pytest.raises(ValueError):
        aggregate(e, s, pairs, names)


def test_fail_closed_for_premature_venue_open_or_double_counting():
    e, s, pairs, names = fixtures()
    s[0]["historical_venue_session_officially_verified"] = "True"
    with pytest.raises(ValueError, match="promoted"):
        aggregate(e, s, pairs, names)
    e, s, pairs, names = fixtures()
    s[0]["any_candidate_horizon_date_changes"] = "True"
    with pytest.raises(ValueError, match="double-counted"):
        aggregate(e, s, pairs, names)


def test_fail_closed_for_event_join_and_duplicate_pairs():
    e, s, pairs, names = fixtures()
    s[0]["original_frozen_event_T"] = "2012-02-15"
    with pytest.raises(ValueError, match="join mismatch"):
        aggregate(e, s, pairs, names)
    e, s, pairs, names = fixtures()
    pairs.append(copy.deepcopy(pairs[0]))
    with pytest.raises(ValueError, match="Duplicate"):
        aggregate(e, s, pairs, names)


def test_fail_closed_for_pattern_mismatch_or_missing_group():
    e, s, pairs, names = fixtures()
    pairs[-1]["group"] = names[0]
    with pytest.raises(ValueError):
        aggregate(e, s, pairs, names)
    e, s, pairs, names = fixtures()
    pairs.pop()
    with pytest.raises(ValueError, match="Missing/extra"):
        aggregate(e, s, pairs, names)


def test_deterministic_serialization_is_strict():
    e, s, pairs, names = fixtures()
    rows = aggregate(e, s, pairs, names)
    csv_out = csv_blob(rows)
    assert len(decode_csv(csv_out)) == 8
    assert csv_out == csv_blob(aggregate(e, s, pairs, names))
    assert canonical({"b": 2, "a": 1}) == b'{"a":1,"b":2}\n'


def test_original_source_archive_contract():
    assert PATTERN_ARTIFACT_ID == 13942492513
    assert SATURDAY_ARTIFACT_ID == 13993494627
    assert ORIGINAL_EVENTS == 2232
    assert EXPECTED_SENSITIVE_EVENTS == 72
    assert len(GROUPS) == 8
