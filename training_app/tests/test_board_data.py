"""大盤策略頁：加權指數歷史（含開高低）與收盤後接上當天收盤（不連網）。"""
from datetime import datetime
from pathlib import Path
import sys
import unittest

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import data  # noqa: E402
from sim.rules import TPE  # noqa: E402


def frame(days):
    n = len(days)
    return pd.DataFrame({"date": days, "open": [100.0 + i for i in range(n)], "high": [102.0 + i for i in range(n)],
                         "low": [99.0 + i for i in range(n)], "close": [101.0 + i for i in range(n)]})


def quote(day, close, **kw):
    q = {"date": day, "time": "13:30:00", "close": close, "open": None, "high": None, "low": None, "prev": None}
    q.update(kw)
    return q


def tpe(*a):
    return datetime(*a, tzinfo=TPE)


class MergeTests(unittest.TestCase):
    def test_drops_today_row_before_close(self):
        h = frame(["2026-12-18", "2026-12-21"])          # FinMind 已經有今天那列
        df, used = data.merge_today(h, None, tpe(2026, 12, 21, 11, 0), set())
        self.assertEqual(df["date"].iloc[-1], "2026-12-18")
        self.assertFalse(used)

    def test_drops_today_row_before_close_even_with_quote(self):
        h = frame(["2026-12-18", "2026-12-21"])
        df, used = data.merge_today(h, quote("2026-12-21", 39880.0), tpe(2026, 12, 21, 13, 15), set())
        self.assertEqual(list(df["date"]), ["2026-12-18"])
        self.assertFalse(used)

    def test_no_merge_before_1330(self):
        df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-21", 39880.0), tpe(2026, 12, 21, 13, 29),
                                    set())
        self.assertFalse(used)
        self.assertEqual(len(df), 1)

    def test_merge_after_close_replaces_today(self):
        df, used = data.merge_today(frame(["2026-12-18", "2026-12-21"]), quote("2026-12-21", 39521.0),
                                    tpe(2026, 12, 21, 13, 31), set())
        self.assertTrue(used)
        self.assertEqual((df["date"].iloc[-1], df["close"].iloc[-1]), ("2026-12-21", 39521.0))
        self.assertEqual(len(df), 2)

    def test_merge_after_close_appends_and_fills_ohl(self):
        df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-21", 39521.0, open=38879.7, high=39621.2),
                                    tpe(2026, 12, 21, 14, 0), set())
        self.assertTrue(used)
        last = df.iloc[-1]
        self.assertEqual((last["date"], last["open"], last["high"], last["low"], last["close"]),
                         ("2026-12-21", 38879.7, 39621.2, 39521.0, 39521.0))
        self.assertEqual(list(df.columns), ["date", "open", "high", "low", "close"])

    def test_after_close_without_quote_keeps_finmind_today(self):
        df, used = data.merge_today(frame(["2026-12-18", "2026-12-21"]), None, tpe(2026, 12, 21, 15, 0), set())
        self.assertFalse(used)
        self.assertEqual(df["date"].iloc[-1], "2026-12-21")

    def test_quote_before_final_close_is_not_merged(self):
        q = quote("2026-12-21", 39400.0, time="13:25:00")      # 13:30 過了，但證交所還沒更新成收盤值
        df, used = data.merge_today(frame(["2026-12-18"]), q, tpe(2026, 12, 21, 13, 30, 20), set())
        self.assertFalse(used)
        self.assertEqual(list(df["date"]), ["2026-12-18"])
        df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-21", 39400.0, time=""),
                                    tpe(2026, 12, 21, 14, 0), set())
        self.assertFalse(used)

    def test_quote_with_other_date_ignored(self):
        df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-18", 1.0), tpe(2026, 12, 21, 13, 40), set())
        self.assertFalse(used)
        self.assertEqual(list(df["close"]), [101.0])

    def test_holiday_never_merges(self):
        df, used = data.merge_today(frame(["2026-12-24", "2026-12-25"]), quote("2026-12-25", 1.0),
                                    tpe(2026, 12, 25, 13, 40), {"2026-12-25"})
        self.assertFalse(used)
        self.assertEqual(list(df["date"]), ["2026-12-24"])

    def test_weekend_never_merges(self):
        df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-19", 1.0), tpe(2026, 12, 19, 14, 0), set())
        self.assertFalse(used)
        self.assertEqual(list(df["date"]), ["2026-12-18"])


FINMIND_BODY = {"data": [
    {"date": "2026-12-21", "open": 38879.71, "max": 39621.2, "min": 38759.42, "close": 39520.69},
    {"date": "2026-12-18", "open": 38000.0, "max": 38500.0, "min": 37900.0, "close": 38437.38},
    {"date": "2026-12-18", "open": 38000.0, "max": 38500.0, "min": 37900.0, "close": 38437.38},
    {"date": "2026-12-17", "open": 0, "max": 0, "min": 0, "close": 0},
    {"date": "2026-12-22", "open": 1, "max": 1, "min": 1, "close": 1},
]}


class FetchTests(unittest.TestCase):
    def test_fetch_finmind_columns_and_order(self):
        seen = {}

        def getter(url, headers):
            seen["url"], seen["headers"] = url, headers
            return FINMIND_BODY

        df, src = data.fetch_index_history("2026-12-21", "tok", getter)
        self.assertEqual(src, "FinMind")
        self.assertEqual(list(df.columns), ["date", "open", "high", "low", "close"])
        self.assertEqual(list(df["date"]), ["2026-12-18", "2026-12-21"])
        self.assertEqual((df["high"].iloc[-1], df["low"].iloc[-1]), (39621.2, 38759.42))
        self.assertIn("data_id=TAIEX", seen["url"])
        self.assertIn("end_date=2026-12-21", seen["url"])
        self.assertEqual(seen["headers"].get("Authorization"), "Bearer tok")

    def test_fetch_without_token_has_no_auth_header(self):
        seen = {}

        def getter(url, headers):
            seen["headers"] = headers
            return FINMIND_BODY

        data.fetch_index_history("2026-12-21", "", getter)
        self.assertNotIn("Authorization", seen["headers"])

    def test_fetch_falls_back_to_yahoo(self):
        def boom(url, headers):
            raise OSError("down")

        y = frame(["2026-12-18", "2026-12-21"])
        old = data._yahoo
        data._yahoo = lambda: y
        try:
            df, src = data.fetch_index_history("2026-12-21", "", boom)
        finally:
            data._yahoo = old
        self.assertEqual(src, "Yahoo")
        self.assertEqual(list(df["date"]), ["2026-12-18", "2026-12-21"])

    def test_empty_finmind_falls_back_and_both_fail_raises(self):
        old = data._yahoo
        data._yahoo = lambda: None
        try:
            with self.assertRaises(RuntimeError) as cm:
                data.fetch_index_history("2026-12-21", "", lambda url, headers: {"data": []})
        finally:
            data._yahoo = old
        self.assertIn("FinMind、Yahoo 都失敗", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
