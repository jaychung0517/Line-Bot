"""Synthetic-only guards for V1.3 extensible feature library.

No FinMind, private source, network, broker, or formal market acceptance.
"""
import copy
from datetime import date, timedelta
import pytest
from research_backtest import v13_open_feature_registry as f


def stock_fixture(n=170):
    start = date(2025, 1, 1)
    bars = []
    for i in range(n):
        op = 100 + i * .02
        d = (start + timedelta(days=i)).isoformat()
        bars.append({
            "date": d, "open": op, "max": op + 1,
            "min": op - 1, "close": op + .1,
            "Trading_Volume": 100000 + i,
            "Trading_money": 10000000,
        })
    return bars, {row["date"]: i for i, row in enumerate(bars)}


def market_fixture(n=130, start_value=15000):
    start = date(2025, 1, 1)
    sessions = [(start + timedelta(days=i)).isoformat() for i in range(n)]
    spot = {d: {"kind": "TWSE_TAIEX_SPOT_PRICE_CANDIDATE",
                "close": start_value + 4 * i} for i, d in enumerate(sessions)}
    return sessions, spot


def test_inventory_is_extendable_and_old_names_cannot_be_overwritten():
    assert len(f.STOCK_NEW) == 9
    assert len(f.MARKET_NEW) == 7
    assert len(f.BASE_REGISTRY) == 16
    more = f.FeatureSpec("pre_new_structure_2027", "structure", "T-1", 253)
    d = f.expand_registry(f.BASE_REGISTRY, [more])
    assert len(d) == 17
    assert len(f.BASE_REGISTRY) == 16
    with pytest.raises(ValueError):
        f.expand_registry(d, [more])
    with pytest.raises(ValueError):
        f.expand_registry(d, [f.FeatureSpec("market_bad_intraday", "trend", "T-1", 120)])
    with pytest.raises(ValueError):
        f.expand_registry(d, [f.FeatureSpec("pre_wrong_time", "trend", "T_close", 120)])


def test_all_stock_features_strictly_tminus1_not_poisoned_t_or_future():
    bars, cal = stock_fixture()
    baseline = f.stock_features_pre_t(bars, 140, cal)
    assert baseline["state"] == "VALID_TMINUS1_EXPLORATORY"
    assert baseline["asof_date"] == bars[139]["date"]
    assert len(baseline["labels"]) == 9
    for key in ("open", "max", "min", "close", "Trading_Volume", "Trading_money"):
        bars[140][key] = -987654321
    assert f.stock_features_pre_t(bars, 140, cal) == baseline
    for j in range(141, len(bars)):
        bars[j]["close"] = 9999999
    assert f.stock_features_pre_t(bars, 140, cal) == baseline


def test_missing_past_bar_or_invalid_ohlcv_is_unknown_not_false():
    bars, cal = stock_fixture()
    assert f.stock_features_pre_t(bars, 119, cal)["state"] == "UNKNOWN_INSUFFICIENT_WARMUP"
    with pytest.raises(ValueError):
        f.stock_features_pre_t(bars, 140, cal, required_prior_bars=60)
    with pytest.raises(IndexError):
        f.stock_features_pre_t(bars, 170, cal)
    broken = copy.deepcopy(bars)
    broken[110]["Trading_Volume"] = 0
    x = f.stock_features_pre_t(broken, 140, cal)
    assert x["state"] == "UNKNOWN_INVALID_HISTORIC_OHLCV"
    assert all(v is None for v in x["labels"].values())
    del cal[bars[139]["date"]]
    assert f.stock_features_pre_t(bars, 140, cal)["state"] == "UNKNOWN_STOCK_SESSION_ALIGNMENT"


def test_breakdown_reclaim_and_no_coerced_unknown_market_rs():
    bars, cal = stock_fixture()
    bars[139]["min"] = 95.0
    x = f.stock_features_pre_t(bars, 140, cal)
    assert x["labels"]["pre_false_breakdown_reclaim40"] is True
    assert x["labels"]["pre_relative_strength20_gt_taiex"] is None
    benchmark = {b["date"]: 10000.0 for b in bars[:140]}
    x = f.stock_features_pre_t(bars, 140, cal, taiex_price_tminus1=benchmark)
    assert x["labels"]["pre_relative_strength20_gt_taiex"] is True
    benchmark.pop(bars[130]["date"])
    assert f.stock_features_pre_t(
        bars, 140, cal, taiex_price_tminus1=benchmark
    )["labels"]["pre_relative_strength20_gt_taiex"] is None


def test_market_t_finalized_only_and_rejects_total_return():
    sessions, spot = market_fixture()
    t = sessions[120]
    x = f.market_features_at_final_t(spot, sessions, t)
    assert x["state"] == "UNKNOWN_T_CLOSE_NOT_FINAL"
    assert all(v is None for v in x["labels"].values())
    good = f.market_features_at_final_t(
        spot, sessions, t, t_session_finalized=True
    )
    assert good["state"] == "EXPLORATORY_CANDIDATE_SPOT_ONLY"
    assert len(good["labels"]) == 7
    assert good["labels"]["market_ema5_up_5"]
    assert good["labels"]["market_ema5_gt_ema10_gt_ema20"]
    assert good["formal_market_source_accepted"] is False
    assert good["investable"] is False
    spot[sessions[121]]["close"] = 99999999
    assert f.market_features_at_final_t(
        spot, sessions, t, t_session_finalized=True
    ) == good
    spot[t]["kind"] = "FinMind_TaiwanStockTotalReturnIndex"
    assert f.market_features_at_final_t(
        spot, sessions, t, t_session_finalized=True
    )["state"] == "UNKNOWN_NOT_SPOT_PRICE_SOURCE"


def test_index_gap_at_t_and_calendar_not_silently_forward_filled():
    sessions, spot = market_fixture()
    t = sessions[120]
    del spot[sessions[100]]
    result = f.market_features_at_final_t(
        spot, sessions, t, t_session_finalized=True
    )
    assert result["state"] == "UNKNOWN_MISSING_INDEX_DAY_OR_WARMUP"
    assert all(x is None for x in result["labels"].values())
    sessions2 = list(reversed(sessions))
    assert f.market_features_at_final_t(
        spot, sessions2, t, t_session_finalized=True
    )["state"] == "UNKNOWN_INDEPENDENT_SESSION_PROOF"


def test_bh_adjustment_is_monotone_and_fails_nonfinite_input():
    out = f.benjamini_hochberg({"a": .01, "b": .02, "c": .5})
    assert out["a"] == pytest.approx(.03)
    assert out["b"] == pytest.approx(.03)
    assert out["c"] == pytest.approx(.5)
    with pytest.raises(ValueError):
        f.benjamini_hochberg({"p": float("nan")})
    with pytest.raises(ValueError):
        f.benjamini_hochberg({"p": -1})
