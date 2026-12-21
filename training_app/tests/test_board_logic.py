"""大盤策略頁：價位、距離、盤中狀態與調整紀錄的純邏輯（不連網）。"""
from datetime import datetime
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board  # noqa: E402,F401  （把 repo 根目錄加進 sys.path）
from board import logic  # noqa: E402
from sim.rules import TPE  # noqa: E402
import index_strategy as ix  # noqa: E402


def series(n=900, seed=1, end="2026-12-18"):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.013, n)
    r[400:430] = -0.012                                   # 製造一段大跌與反彈
    r[430:470] = 0.01
    return pd.bdate_range(end=end, periods=n).strftime("%Y-%m-%d"), 10000 * np.cumprod(1 + r)


def tpe(*a):
    return datetime(*a, tzinfo=TPE)


class LevelTests(unittest.TestCase):
    def test_tier_boundaries(self):
        self.assertEqual([logic.tier(v) for v in (2.0, -2.0, 2.01, 10.0, -10.0, 10.01, -10.5)],
                         ["near", "near", "mid", "mid", "mid", "far", "far"])

    def test_tier_float_noise_at_two_percent(self):
        self.assertEqual(logic.tier((102.0 / 100.0 - 1) * 100), "near")

    def test_levels_distance(self):
        L = logic.levels([{"price": 42493.0, "dir": ">=", "text": "買 100% 正2（底部加碼）", "tag": "買正2", "dyn": True}],
                         39520.69, 39880.0)
        self.assertAlmostEqual(L[0]["pts"], 2972.31, places=2)
        self.assertAlmostEqual(L[0]["pct"], 7.5209, places=3)
        self.assertAlmostEqual(L[0]["live_pct"], 6.5521, places=3)
        self.assertEqual(L[0]["tier"], "mid")
        self.assertEqual((L[0]["tag"], L[0]["dyn"], L[0]["dir"]), ("買正2", True, ">="))

    def test_levels_without_live_keeps_order(self):
        trig = [{"price": 110.0, "dir": ">=", "text": "a", "tag": "B 買回", "dyn": True},
                {"price": 95.0, "dir": "<", "text": "b", "tag": "底部停損", "dyn": False}]
        L = logic.levels(trig, 100.0, None)
        self.assertEqual([x["price"] for x in L], [110.0, 95.0])
        self.assertEqual([x["tier"] for x in L], ["mid", "mid"])
        self.assertTrue(all(x["live_pct"] is None for x in L))

    def test_board_args_matches_line_message(self):
        st = ix.compute(*series())
        a = logic.board_args(st, None, tpe(2026, 12, 21, 20, 0), set(), "FinMind")
        self.assertEqual([x["price"] for x in a["levels"]], [t["price"] for t in ix.triggers(st)])
        self.assertEqual(a["alloc"], ix.alloc_text(st.iloc[-1]))
        status, _ = ix.messages(st, "FinMind")
        self.assertIn(a["alloc"], status)
        self.assertEqual(a["asof"], "2026-12-18")
        self.assertAlmostEqual(a["close"], float(st["close"].iloc[-1]))
        self.assertAlmostEqual(a["prev"], float(st["close"].iloc[-2]))
        self.assertEqual(a["src"], "FinMind")

    def test_board_args_live_on(self):
        st = ix.compute(*series())
        c = float(st["close"].iloc[-1])
        q = {"date": "2026-12-21", "time": "13:15:05", "close": c * 1.01, "open": c, "high": c * 1.02, "low": c,
             "prev": c}
        a = logic.board_args(st, q, tpe(2026, 12, 21, 13, 15), set(), "FinMind")
        self.assertEqual(a["live_state"], "on")
        self.assertEqual(a["live"]["time"], "13:15")
        self.assertAlmostEqual(a["live"]["value"], c * 1.01)
        self.assertAlmostEqual(a["live"]["pts"], c * 0.01)
        self.assertAlmostEqual(a["live"]["pct"], 1.0)
        self.assertTrue(all(x["live_pct"] is not None for x in a["levels"]))

    def test_board_args_is_plain_json(self):
        import json
        st = ix.compute(*series())
        json.dumps(logic.board_args(st, None, tpe(2026, 12, 21, 20, 0), set(), "FinMind"))


class SessionTests(unittest.TestCase):
    def test_target_day_after_friday_close_is_monday(self):
        self.assertEqual(logic.target_day("2026-12-18", set()), "2026-12-21")

    def test_target_day_skips_holiday(self):
        self.assertEqual(logic.target_day("2026-12-24", {"2026-12-25"}), "2026-12-28")

    def test_live_window(self):
        self.assertEqual([logic.is_live(tpe(2026, 12, 21, h, m), set()) for h, m in ((8, 59), (9, 0), (13, 29), (13, 30))],
                         [False, True, True, False])
        self.assertFalse(logic.is_live(tpe(2026, 12, 19, 10, 0), set()))   # 週六
        self.assertFalse(logic.is_live(tpe(2026, 12, 25, 10, 0), {"2026-12-25"}))

    def test_live_window_converts_timezone(self):
        from datetime import timezone
        self.assertTrue(logic.is_live(datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc), set()))   # 台灣 10:00

    def test_expected_close_day(self):
        self.assertEqual(logic.expected_close_day(tpe(2026, 12, 21, 13, 29), set()), "2026-12-18")
        self.assertEqual(logic.expected_close_day(tpe(2026, 12, 21, 13, 30), set()), "2026-12-21")
        self.assertEqual(logic.expected_close_day(tpe(2026, 12, 20, 12, 0), set()), "2026-12-18")   # 週日
        self.assertEqual(logic.expected_close_day(tpe(2026, 12, 28, 8, 0), {"2026-12-25"}), "2026-12-24")

    def test_day_label(self):
        self.assertEqual(logic.day_label("2026-12-22"), "12/22（二）")
        self.assertEqual(logic.day_label("2026-12-21"), "12/21（一）")
        self.assertEqual(logic.day_label("2027-01-03"), "1/3（日）")

    def test_live_quote_with_old_date_is_fail(self):
        st = ix.compute(*series())
        q = {"date": "2026-12-18", "time": "13:30:00", "close": 1.0, "open": None, "high": None, "low": None,
             "prev": None}
        a = logic.board_args(st, q, tpe(2026, 12, 21, 9, 2), set(), "FinMind")
        self.assertEqual(a["live_state"], "fail")
        self.assertIsNone(a["live"])
        self.assertTrue(all(x["live_pct"] is None for x in a["levels"]))

    def test_live_quote_missing_is_fail(self):
        st = ix.compute(*series())
        a = logic.board_args(st, None, tpe(2026, 12, 21, 10, 0), set(), "FinMind")
        self.assertEqual(a["live_state"], "fail")
        self.assertIsNone(a["live"])

    def test_stale_when_today_close_missing(self):
        st = ix.compute(*series())
        a = logic.board_args(st, None, tpe(2026, 12, 21, 15, 0), set(), "FinMind")
        self.assertTrue(a["stale"])
        self.assertEqual(a["expected"], "2026-12-21")
        self.assertTrue(a["title"].startswith("12/21（一）"))
        self.assertEqual(a["live_state"], "off")

    def test_not_stale_in_evening_of_close_day(self):
        st = ix.compute(*series(end="2026-12-21"))
        a = logic.board_args(st, None, tpe(2026, 12, 21, 20, 0), set(), "FinMind")
        self.assertFalse(a["stale"])
        self.assertEqual(a["title"], "12/22（二） 收盤的觸發價")

    def test_title_on_saturday_is_monday(self):
        st = ix.compute(*series())
        a = logic.board_args(st, None, tpe(2026, 12, 19, 11, 0), set(), "FinMind")
        self.assertTrue(a["title"].startswith("12/21（一）"))
        self.assertEqual(a["live_state"], "off")
        self.assertIsNone(a["live"])
        self.assertFalse(a["stale"])


class TextTests(unittest.TestCase):
    def test_state_line_and_details(self):
        for seed in (1, 2, 3):
            d, c = series(seed=seed)
            st = ix.compute(d, c)
            for k in range(300, len(st), 41):
                s = st.iloc[: k + 1]
                r = s.iloc[-1]
                line = logic.state_line(s)
                b = f"B {'持有中' if r['b'] else '出場中'}（{ix._label(ix._since(s, 'b'))} 起）"
                self.assertTrue(line.startswith(b + "・底部"), line)
                word = "加碼期間" if r["on"] else "等待確認" if r["armed"] else "未成立"
                self.assertIn("底部" + word, line)
                self.assertEqual(line.endswith("（B 買回時直接 100% 正2）"), bool(r["on"] and not r["b"]))
                rows = logic.details(s)
                self.assertEqual([x[0] for x in rows], ["底部", "波動", "均線"])
                self.assertIn(f"EMA60 {r['ema60']:,.0f}", rows[2][1])
                self.assertIn(f"{r['vol20']:.1f}%", rows[1][1])


class ChangeTests(unittest.TestCase):
    def test_changes_newest_first_and_since(self):
        st = ix.compute(*series())
        C = logic.changes(st, since="2016-06-01")
        self.assertTrue(C)
        self.assertTrue(all(c["d"] >= "2016-06-01" for c in C))
        self.assertEqual([c["d"] for c in C], sorted((c["d"] for c in C), reverse=True))
        self.assertTrue(all(abs(c["to"] - c["frm"]) > 1e-9 for c in C))
        self.assertEqual(set(C[0]), {"d", "frm", "to", "close", "why"})

    def test_changes_reason_matches_line(self):
        st = ix.compute(*series())
        C = logic.changes(st, since="2016-06-01")
        i = int(np.flatnonzero(st["date"].to_numpy() == C[-1]["d"])[0])
        self.assertEqual(C[-1]["why"], ix.reason_text(st.iloc[: i + 1]))
        self.assertEqual(C[-1]["to"], round(float(st["expo"].iloc[i]), 2))

    def test_alloc_short(self):
        self.assertEqual([logic.alloc_short(x) for x in (0, 1, 1.23, 2)],
                         ["現金", "0050 100%", "0050 77%＋正2 23%", "0050 0%＋正2 100%"])


if __name__ == "__main__":
    unittest.main()
