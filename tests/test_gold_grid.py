import numpy as np
import pandas as pd
import pytest

from gold_grid.backtest import BacktestConfig, _Basket, _layer_lot, run_backtest
from gold_grid.data import session_labels, spot_session_mask
from gold_grid.indicator import IndicatorParams, compute_signals, rsi


def bars_from_close(close, spread_hl=0.0, start="2026-03-02 01:00"):
    close = np.asarray(close, dtype=float)
    idx = pd.date_range(start, periods=len(close), freq="1min", tz="UTC")
    op = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": op, "high": np.maximum(op, close) + spread_hl,
                         "low": np.minimum(op, close) - spread_hl, "close": close}, index=idx)


def test_rsi_bounds_and_direction():
    up = pd.Series(np.arange(1, 60, dtype=float))
    assert rsi(up, 9).iloc[-1] == pytest.approx(100.0)
    zig = pd.Series(100 + np.sin(np.arange(200) / 3.0))
    r = rsi(zig, 9).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_flip_then_numbered_adds_and_no_duplicate_flip():
    # 先漲（RSI 高）→ 下跌觸發翻多 → 繼續下跌時出現加碼
    rng = np.random.default_rng(3)
    c = np.r_[np.linspace(100, 110, 60), 110 - np.cumsum(np.abs(rng.normal(0.4, 0.3, 80))),
              np.linspace(80, 95, 60)]
    sig = compute_signals(bars_from_close(c))
    s = sig[sig.signal != 0]
    assert len(s) > 0
    # 每次翻轉都從 (1) 開始，同方向不會出現第二個翻轉
    flips = s[s.is_flip]
    assert (flips.seq == 1).all()
    assert (flips.signal.diff().fillna(1) != 0).all()
    # 加碼訊號的方向一定等於當時方向，編號連續遞增
    adds = s[~s.is_flip]
    assert (adds.signal == adds.bias).all()
    for _, grp in s.groupby((s.is_flip).cumsum()):
        assert list(grp.seq) == list(range(1, len(grp) + 1))


def test_tp_line_is_sma_at_signal_bar():
    rng = np.random.default_rng(7)
    c = 100 + np.cumsum(rng.normal(0, 0.5, 400))
    bars = bars_from_close(c)
    p = IndicatorParams()
    sig = compute_signals(bars, p)
    sma = bars.close.rolling(p.tp_len).mean()
    m = sig.signal != 0
    assert np.allclose(sig.tp_line[m], sma[m])
    assert sig.tp_line[~m].isna().all()


def test_layer_lot_rounding_and_schedule():
    cfg = BacktestConfig(base_lot=0.01, lot_multiplier=1.5)
    assert [round(_layer_lot(cfg, k), 2) for k in range(1, 5)] == [0.01, 0.02, 0.02, 0.03]
    cfg2 = BacktestConfig(base_lot=0.01, lot_schedule=(1, 5, 10))
    assert [round(_layer_lot(cfg2, k), 2) for k in range(1, 5)] == [0.01, 0.05, 0.10, 0.10]


def test_basket_pnl_and_target_price():
    b = _Basket(side=1)
    b.add(0.01, 3750.89)
    b.add(0.05, 3744.38)
    # 影片 12/09 03:52 那組：兩單一起在 3746.38 平倉，合計 +5.49
    assert b.pnl_at(3746.38) == pytest.approx(5.49, abs=1e-6)
    px = b.price_for_pnl(5.49)
    assert px == pytest.approx(3746.38, abs=1e-6)
    s = _Basket(side=-1)
    s.add(0.02, 3766.37); s.add(0.03, 3773.64); s.add(0.06, 3781.87)
    assert s.pnl_at(3776.12) == pytest.approx(-19.50 - 7.44 + 34.50, abs=1e-6)


def _single_signal(bars, at, side, tp):
    sig = pd.DataFrame(index=bars.index)
    sig["signal"] = 0; sig["seq"] = 0; sig["is_flip"] = False; sig["tp_line"] = np.nan; sig["bias"] = 0
    sig.iloc[at, sig.columns.get_loc("signal")] = side
    sig.iloc[at, sig.columns.get_loc("is_flip")] = True
    sig.iloc[at, sig.columns.get_loc("tp_line")] = tp
    return sig


def test_line_take_profit_fill_with_spread():
    c = [100, 100, 100, 101, 102, 103, 103]
    bars = bars_from_close(c)
    sig = _single_signal(bars, at=1, side=1, tp=102.5)
    r = run_backtest(bars, BacktestConfig(spread=0.2, initial_equity=1000), signals=sig)
    t = r.trades.iloc[0]
    assert t.entry_px == pytest.approx(100.1)          # 下一根開盤 + 半個點差
    assert t.exit_px == pytest.approx(102.5)           # bid 碰到停利線，限價成交
    assert t.pnl == pytest.approx((102.5 - 100.1) * 100 * 0.01)
    assert r.equity.iloc[-1] == pytest.approx(1000 + t.pnl)


def test_basket_stop_and_stop_out():
    c = [100, 100] + list(np.linspace(99, 60, 30))
    bars = bars_from_close(c)
    sig = _single_signal(bars, at=1, side=1, tp=150.0)
    r = run_backtest(bars, BacktestConfig(spread=0.0, basket_stop_usd=10.0), signals=sig)
    assert r.baskets.reason.iloc[0] == "basket_stop"
    assert r.baskets.pnl.iloc[0] == pytest.approx(-10.0)
    # 不設停損、本金很小 → 被強平
    r2 = run_backtest(bars, BacktestConfig(spread=0.0, initial_equity=30, base_lot=0.05), signals=sig)
    assert r2.stop_outs >= 1 or r2.blown_at is not None


def test_max_layers_and_trade_hours():
    rng = np.random.default_rng(11)
    c = 100 + np.cumsum(rng.normal(0, 0.6, 3000))
    bars = bars_from_close(c, spread_hl=0.2)
    r = run_backtest(bars, BacktestConfig(max_layers=2, initial_equity=1e6))
    assert r.baskets.layers.max() <= 2
    r2 = run_backtest(bars, BacktestConfig(trade_hours_utc=(2, 3), initial_equity=1e6))
    opened = r2.baskets.open_ts
    assert ((opened.dt.hour == 2) | (opened.dt.hour == 3)).all()  # 訊號在 2 點，成交可能在下一根（3 點整）


def test_spot_session_mask_weekend_and_daily_break():
    ts = pd.DatetimeIndex(["2026-12-04 21:30", "2026-12-05 12:00", "2026-12-06 22:30",
                           "2026-12-07 22:30", "2026-12-07 23:30"], tz="UTC")
    # 週五 16:30 NY 開、週六關、週日 17:30 NY 關、週一 17:30 NY（每日休市）關、18:30 NY 開
    assert list(spot_session_mask(ts)) == [True, False, False, False, True]


def test_session_labels_winter_and_summer():
    # 冬令（12 月，台灣時間 = UTC+8）：07:30 亞洲、15:30 歐洲、21:30 美洲、04:30 美洲
    win = pd.DatetimeIndex(["2026-12-02 23:30", "2026-12-02 07:30", "2026-12-02 13:30", "2026-12-02 20:30"], tz="UTC")
    assert list(session_labels(win)) == ["asia", "europe", "us", "us"]
    # 夏令（7 月）：倫敦 06:30 亞洲、07:30 歐洲；紐約 08:30 美洲
    summer = pd.DatetimeIndex(["2026-07-08 05:30", "2026-07-08 06:30", "2026-07-08 12:30"], tz="UTC")
    assert list(session_labels(summer)) == ["asia", "europe", "us"]


def _two_signals(bars, at, side, tp):
    sig = _single_signal(bars, at=at[0], side=side, tp=tp)
    sig.iloc[at[1], sig.columns.get_loc("signal")] = side
    sig.iloc[at[1], sig.columns.get_loc("tp_line")] = tp
    return sig


def test_session_modes_add_and_flatten():
    # 12/02 06:50 UTC 起：06:59 以前是亞洲盤，07:00 起是歐洲盤；價格先跌到 90 再漲回 100
    c = list(np.linspace(100, 90, 20)) + list(np.linspace(90, 100, 10))
    bars = bars_from_close(c, start="2026-12-02 06:50")
    sig = _two_signals(bars, at=(1, 12), side=1, tp=99.9)    # 第二個訊號在 07:02（盤外）
    base = dict(spread=0.0, initial_equity=1e6, sessions=("asia",))
    r = run_backtest(bars, BacktestConfig(session_mode="open_only", **base), signals=sig)
    assert r.baskets.layers.iloc[0] == 2                     # 盤外照常加碼
    r = run_backtest(bars, BacktestConfig(session_mode="no_add", **base), signals=sig)
    assert r.baskets.layers.iloc[0] == 1                     # 盤外不加碼
    r = run_backtest(bars, BacktestConfig(session_mode="flatten", **base), signals=sig)
    b = r.baskets.iloc[0]
    assert b.reason == "session_end" and b.close_ts == pd.Timestamp("2026-12-02 06:59", tz="UTC")
    assert b.pnl == pytest.approx((c[9] - c[1]) * 100 * 0.01)  # 06:51 訊號 → 06:52 開盤進場，06:59 收盤平倉
    assert len(r.baskets) == 1
