"""Offline source gate, modeled order ledger and non-fabricated status QA."""
import hashlib
import json

import pytest

from research_backtest.v13_fixed_capital_stream_replay import (
    ALL_EXIT_IDS, replay_one, run,
)


def event(tick=.1):
    highs = [96, 97, 120, 98, 97, 96, 110, 96, 95, 100]
    hist = [
        dict(date=f"2026-10-{i:02}", open=95, high=h, low=90,
             close=95, ema5=94, ema10=94)
        for i, h in enumerate(highs, 1)
    ]
    hist[-1].update(open=95, high=100, low=94, close=99)
    return {
        "code": "1101", "signal_date": "2026-10-10",
        "original_source_sha256": "a" * 64,
        "entry_spec": {
            "signal_close": 99, "signal_high": 100,
            "prior_completed_k_low": 94,
            "pattern_structural_stop": 90, "atr14_prior": 5,
        },
        "asof_bars": hist,
        "future_bars": [{
            "date": "2026-10-11", "open": 99, "high": 122,
            "low": 89, "close": 105, "ema5": 100, "ema10": 100,
        }],
        "historical_tick_size": tick,
    }


def source(tmp_path, events):
    f = tmp_path / "owner_private_event_bars.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in events), encoding="utf-8")
    return f, hashlib.sha256(f.read_bytes()).hexdigest()


def test_all_11_variants_emit_actual_integer_buy_and_sell_fee_lines():
    rows, ledger = replay_one(event(), principal_ntd=500,
                              costs=__import__("research_backtest.v13_actual_money_return_accounting",
                                               fromlist=["TaiwanCostAssumption"]).TaiwanCostAssumption())
    assert {x["mode"] for x in rows} == set(ALL_EXIT_IDS)
    assert len(rows) == 11
    assert len([x for x in ledger if x["side"] == "BUY_ASSUMED_OPEN"]) == 11
    assert len([x for x in ledger if x["side"] == "SELL_ASSUMED_OHLC"]) == 11
    assert all(x["status"] == "SIMULATED_EXIT" for x in rows)
    assert all(x["net_profit_ntd"] is not None for x in rows)
    for mode in ALL_EXIT_IDS:
        a = [x for x in ledger if x["mode"] == mode]
        assert a[0]["shares"] == a[1]["shares"] >= 4
        assert a[0]["commission_ntd"] > 0
        assert a[1]["commission_ntd"] > 0
        assert a[1]["tax_ntd"] > 0


def test_unknown_tick_blocks_two_new_e3_modes_without_zero_filling():
    rows, ledger = replay_one(event(tick=None), principal_ntd=500,
                              costs=__import__("research_backtest.v13_actual_money_return_accounting",
                                               fromlist=["TaiwanCostAssumption"]).TaiwanCostAssumption())
    e3 = [x for x in rows if x["mode"] in ("E3_EMA5", "E3_EMA10")]
    assert len(e3) == 2
    assert all(x["status"] == "UNVERIFIED_HISTORICAL_TICK" for x in e3)
    assert all(x["net_R"] is None and x["net_return_pct"] is None for x in e3)
    assert not any(x["mode"] in ("E3_EMA5", "E3_EMA10") for x in ledger)


def test_stream_writes_private_derived_mode_ledger_and_sha(tmp_path):
    f, original = source(tmp_path, [event()])
    out = tmp_path / "verified_derived"
    qa = run(f, out, expected_sha256=original, expected_events=1, principal_ntd=500)
    assert qa["mode_count"] == 11
    assert qa["scenario_count"] == 11
    assert qa["model_fills_not_real_exchange_executions"]
    assert qa["portfolio_chronological_cash_management_not_yet_simulated"]
    assert len((out / "scenarios.jsonl").read_text().splitlines()) == 11
    assert len((out / "modeled_order_fills.jsonl").read_text().splitlines()) == 22
    for filename, sha in qa["derived_file_sha256"].items():
        assert hashlib.sha256((out / filename).read_bytes()).hexdigest() == sha


def test_invalid_sha_duplicate_and_wrong_expected_population_fail_closed(tmp_path):
    f, digest = source(tmp_path, [event()])
    with pytest.raises(ValueError, match="SHA mismatch"):
        run(f, tmp_path / "bad_sha", expected_sha256="b" * 64,
            expected_events=1, principal_ntd=500)
    assert not (tmp_path / "bad_sha").exists()
    with pytest.raises(ValueError, match="count mismatch"):
        run(f, tmp_path / "wrong_population", expected_sha256=digest,
            expected_events=2, principal_ntd=500)
    assert not (tmp_path / "wrong_population").exists()
    f2, digest2 = source(tmp_path, [event(), event()])
    with pytest.raises(ValueError, match="Duplicate code/T"):
        run(f2, tmp_path / "duplicate", expected_sha256=digest2,
            expected_events=2, principal_ntd=500)
    assert not (tmp_path / "duplicate").exists()


def test_censored_event_and_future_leak_cannot_become_completed_pnl(tmp_path):
    e = event()
    e["future_bars"] = []
    rows, ledger = replay_one(
        e, principal_ntd=500,
        costs=__import__("research_backtest.v13_actual_money_return_accounting",
                         fromlist=["TaiwanCostAssumption"]).TaiwanCostAssumption())
    assert len(rows) == 11
    assert ledger == []
    assert all(x["status"] == "RIGHT_CENSORED" for x in rows if x["mode"] not in ("E3_EMA5", "E3_EMA10"))
    assert all(x["net_profit_ntd"] is None for x in rows)
    e["future_bars"] = [dict(date="2026-10-10", open=99, high=100,
                              low=90, close=98)]
    with pytest.raises(ValueError, match="Future data leaked"):
        replay_one(e, principal_ntd=500,
                   costs=__import__("research_backtest.v13_actual_money_return_accounting",
                                    fromlist=["TaiwanCostAssumption"]).TaiwanCostAssumption())
