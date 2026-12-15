"""模擬下單：交易規則（純函式，不連網）。"""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.rules import (TPE, Trade, append_note, can_cancel, combine_tags, fill_buy, fill_sell, holding_days,
                       is_held, is_trading_day, next_trading_day, ret_pct, sell_target_date, status, stop_exit,
                       stop_hit)

BARS = {"d": ["2026-12-09", "2026-12-10", "2026-12-11"], "o": [118.0, 119.5, 121.0], "h": [120.0, 126.0, 135.0],
        "l": [117.0, 119.0, 119.0], "c": [119.0, 125.0, 129.5], "v": [1000, 2000, 9726]}
BARS_WITHOUT_1210 = {k: [v[0], v[2]] for k, v in BARS.items()}
BARS_WITHOUT_1210["c"] = [125.0, 129.5]


def tpe(*a):
    return datetime(*a, tzinfo=TPE)


class TradingDayTests(unittest.TestCase):
    def test_next_trading_day_skips_weekend_and_holiday(self):
        self.assertEqual(next_trading_day("2026-12-11", set()), "2026-12-14")
        self.assertEqual(next_trading_day("2026-12-11", {"2026-12-14"}), "2026-12-15")

    def test_is_trading_day(self):
        self.assertTrue(is_trading_day("2026-12-11", set()))
        self.assertFalse(is_trading_day("2026-12-12", set()))
        self.assertFalse(is_trading_day("2026-12-11", {"2026-12-11"}))


class FillTests(unittest.TestCase):
    def test_backfill_buy_uses_day_after_click_not_signal(self):  # 12/10 補買 12/8 的訊號
        self.assertEqual(fill_buy("2026-12-10", BARS), ("2026-12-11", 121.0))
        self.assertIsNone(fill_buy("2026-12-11", BARS))  # 待開盤

    def test_sell_target_date_taipei(self):
        utc = timezone.utc
        self.assertEqual(sell_target_date(datetime(2026, 12, 11, 12, 0, tzinfo=utc), set()), "2026-12-11")  # 週五 20:00
        self.assertEqual(sell_target_date(datetime(2026, 12, 11, 17, 0, tzinfo=utc), set()), "2026-12-11")  # 台灣週六 01:00
        self.assertEqual(sell_target_date(datetime(2026, 12, 11, 3, 0, tzinfo=utc), set()), "2026-12-11")   # 盤中 11:00
        self.assertEqual(sell_target_date(tpe(2026, 12, 14, 20, 0), {"2026-12-14"}), "2026-12-11")         # 假日按

    def test_fill_sell_missing_bar(self):
        self.assertEqual(fill_sell("2026-12-11", BARS), 129.5)
        self.assertIsNone(fill_sell("2026-12-14", BARS))  # 待收盤
        self.assertEqual(fill_sell("2026-12-10", BARS_WITHOUT_1210), 125.0)  # 臨時休市：用前一根


class StatusTests(unittest.TestCase):
    def test_status_and_cancel_window(self):
        t = Trade(click="2026-12-11", code="1519")
        self.assertEqual(status(t, tpe(2026, 12, 14, 8, 59), set()), "pending_open")
        self.assertTrue(can_cancel(t, tpe(2026, 12, 14, 8, 59), set()))
        self.assertEqual(status(t, tpe(2026, 12, 14, 9, 0), set()), "filled_wait")
        self.assertFalse(can_cancel(t, tpe(2026, 12, 14, 9, 0), set()))

    def test_cancel_window_in_utc(self):  # 台灣 12/14 08:59 ＝ UTC 12/14 00:59
        t = Trade(click="2026-12-11", code="1519")
        self.assertTrue(can_cancel(t, datetime(2026, 12, 14, 0, 59, tzinfo=timezone.utc), set()))
        self.assertFalse(can_cancel(t, datetime(2026, 12, 14, 1, 0, tzinfo=timezone.utc), set()))

    def test_status_after_fill(self):
        now = tpe(2026, 12, 15, 20, 0)
        self.assertEqual(status(Trade("2026-12-11", "1519", buy_price=121.0), now, set()), "open")
        self.assertEqual(status(Trade("2026-12-11", "1519", buy_price=121.0, sell_date="2026-12-15"), now, set()),
                         "pending_close")
        self.assertEqual(status(Trade("2026-12-11", "1519", buy_price=121.0, sell_date="2026-12-15", sell_price=130.0),
                                now, set()), "closed")

    def test_is_held(self):
        trades = [Trade("2026-12-01", "2330", buy_price=1.0, sell_date="2026-12-02", sell_price=2.0),
                  Trade("2026-12-11", "1519")]
        self.assertTrue(is_held(trades, "1519"))
        self.assertFalse(is_held(trades, "2330"))
        self.assertEqual(trades[1].key, ("2026-12-11", "1519"))


class HelperTests(unittest.TestCase):
    def test_small_helpers(self):
        self.assertEqual(ret_pct(121.0, 129.5), 7.02)
        self.assertEqual(combine_tags([]), "自選")
        self.assertEqual(combine_tags(["低檔FVG回踩", "老余 ICT破底翻"]), "低檔FVG回踩＋老余 ICT破底翻")
        self.assertEqual(append_note("a", "b"), "a；b")
        self.assertEqual(append_note("", "b"), "b")
        self.assertEqual(append_note("a", ""), "a")
        self.assertEqual(holding_days(BARS, "2026-12-10", "2026-12-11"), 2)


if __name__ == "__main__":
    unittest.main()


def sbars(*days):
    """(日期, 開, 高, 低, 收) → K 棒 dict。"""
    return {"d": [d[0] for d in days], "o": [d[1] for d in days], "h": [d[2] for d in days],
            "l": [d[3] for d in days], "c": [d[4] for d in days], "v": [1] * len(days)}


D15 = ("2026-12-15", 105.0, 106.0, 101.0, 102.0)


def held(**kw):
    kw = {"buy_price": 105.0, "stop": 100.0, "stop_from": "2026-12-15", **kw}
    return Trade("2026-12-14", "2330", **kw)


class StopHitTests(unittest.TestCase):
    def test_touched_intraday_sells_at_stop(self):
        b = sbars(D15, ("2026-12-16", 102.0, 103.0, 98.0, 99.0))
        self.assertEqual(stop_hit(held(), b), ("2026-12-16", 100.0))

    def test_gap_below_stop_sells_at_open(self):
        b = sbars(D15, ("2026-12-16", 99.0, 99.5, 97.0, 98.0))
        self.assertEqual(stop_hit(held(), b), ("2026-12-16", 99.0))

    def test_not_touched_keeps_holding(self):
        b = sbars(D15, ("2026-12-16", 102.0, 103.0, 100.5, 101.0))
        self.assertIsNone(stop_hit(held(), b))

    def test_lows_before_effective_date_are_ignored(self):
        b = sbars(("2026-12-15", 105.0, 106.0, 99.0, 102.0), ("2026-12-16", 102.0, 103.0, 100.5, 101.0))
        self.assertIsNone(stop_hit(held(stop_from="2026-12-16"), b))

    def test_buy_day_opening_below_stop_exits_at_open(self):
        b = sbars(("2026-12-15", 97.0, 98.0, 96.0, 97.5))
        self.assertEqual(stop_hit(held(buy_price=None), b), ("2026-12-15", 97.0))

    def test_stop_beats_pending_close_sell_same_day(self):
        b = sbars(D15, ("2026-12-16", 102.0, 103.0, 98.0, 99.0))
        self.assertEqual(stop_hit(held(sell_date="2026-12-16"), b), ("2026-12-16", 100.0))

    def test_pending_sell_ends_the_window(self):
        b = sbars(D15, ("2026-12-16", 102.0, 103.0, 100.5, 101.0), ("2026-12-17", 95.0, 96.0, 90.0, 91.0))
        self.assertIsNone(stop_hit(held(sell_date="2026-12-16"), b))

    def test_no_check_when_closed_locked_or_unset(self):
        b = sbars(D15, ("2026-12-16", 99.0, 99.5, 97.0, 98.0))
        for t in (held(sell_date="2026-12-16", sell_price=98.0), held(locked=True), held(stop=None),
                  held(stop_from=None)):
            self.assertIsNone(stop_hit(t, b))

    def test_stop_exit(self):
        self.assertTrue(stop_exit(held(stop_from="2026-12-16", sell_date="2026-12-16", sell_price=100.0)))
        self.assertFalse(stop_exit(held(stop_from="2026-12-16", sell_date="2026-12-15", sell_price=99.0)))
        self.assertFalse(stop_exit(held(sell_date="2026-12-16", sell_price=105.0)))
        self.assertFalse(stop_exit(held(stop=None, sell_date="2026-12-16", sell_price=90.0)))
