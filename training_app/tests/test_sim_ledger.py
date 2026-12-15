"""模擬下單：買入／取消／賣出／補價格／重置、畫面資料、重複事件過濾。全部用記憶體試算表與台灣時間。"""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.ledger import (LedgerError, ReadOnlyStore, buy, cancel, fill_industry, fill_stop_from, load_trades,
                        needs_industry, parse_stop, set_stop, refresh_prices, reset,
                        sell, should_handle, trade_views)
from sim.rules import TPE, Trade, status
from sim.sheet import HEADER, MemoryStore, trade_to_row

HOL: set[str] = set()
BARS = {"d": ["2026-12-09", "2026-12-10", "2026-12-11"], "o": [118.0, 119.5, 121.0],
        "h": [120.0, 126.0, 130.0], "l": [117.0, 119.0, 120.5], "c": [119.0, 125.0, 129.5], "v": [1, 2, 3]}
BARS_1214 = {k: v + [x] for (k, v), x in zip(BARS.items(), ["2026-12-14", 130.0, 133.0, 128.0, 131.0, 4])}


def tpe(m, d, h, mi=0):
    return datetime(2026, m, d, h, mi, tzinfo=TPE)


def store_with(*trades):
    return MemoryStore([HEADER] + [trade_to_row(t) for t in trades])


class BuyCancelTests(unittest.TestCase):
    def test_buy_appends_pending_row(self):
        s = MemoryStore([HEADER])
        t = buy(s, "1519", "華城", ["低檔FVG回踩", "老余 ICT破底翻"], "試單", tpe(12, 11, 20))
        self.assertEqual((t.click, t.tag, t.note, t.row), ("2026-12-11", "低檔FVG回踩＋老余 ICT破底翻", "試單", 2))
        got = load_trades(s, "2026-12-11")
        self.assertEqual(len(got), 1)
        self.assertEqual(status(got[0], tpe(12, 11, 20), HOL), "pending_open")
        self.assertEqual(buy(s, "2330", "台積電", [], "", tpe(12, 11, 20)).tag, "自選")

    def test_buy_uses_taipei_date_on_utc_server(self):
        s = MemoryStore([HEADER])
        t = buy(s, "1519", "華城", [], "", datetime(2026, 12, 11, 17, 0, tzinfo=timezone.utc))
        self.assertEqual(t.click, "2026-12-12")

    def test_buy_rejects_held_and_unknown(self):
        s = MemoryStore([HEADER])
        buy(s, "1519", "華城", [], "", tpe(12, 11, 20))
        with self.assertRaisesRegex(LedgerError, "已持有"):
            buy(s, "1519", "華城", [], "", tpe(12, 11, 21))
        with self.assertRaisesRegex(LedgerError, "查不到"):
            buy(s, "9999", "", [], "", tpe(12, 11, 21))
        self.assertEqual(len(s.read_rows()), 2)

    def test_buy_propagates_store_errors(self):
        class Broken(MemoryStore):
            def append_row(self, values):
                raise PermissionError("403")
        s = Broken([HEADER])
        with self.assertRaises(PermissionError):
            buy(s, "1519", "華城", [], "", tpe(12, 11, 20))
        self.assertEqual(len(s.read_rows()), 1)

    def test_cancel_window(self):
        s = MemoryStore([HEADER])
        buy(s, "1519", "華城", [], "", tpe(12, 11, 20))
        cancel(s, ("2026-12-11", "1519"), tpe(12, 14, 8, 59), HOL)
        self.assertEqual(len(s.read_rows()), 1)
        buy(s, "1519", "華城", [], "", tpe(12, 11, 20))
        with self.assertRaisesRegex(LedgerError, "不能取消"):
            cancel(s, ("2026-12-11", "1519"), tpe(12, 14, 9, 0), HOL)
        with self.assertRaises(LedgerError):
            cancel(s, ("2026-12-11", "2330"), tpe(12, 14, 8), HOL)

    def test_cancel_after_manual_row_insert_deletes_right_row(self):
        s = MemoryStore([HEADER])
        buy(s, "1519", "華城", [], "", tpe(12, 11, 20))
        buy(s, "2330", "台積電", [], "", tpe(12, 11, 20))
        s.rows.insert(1, ["2026/12/01", "50", "元大台灣50", "手動", "", "190", "", "", ""])
        s.rows.insert(3, ["", "", "", "", "", "", "", "", ""])
        cancel(s, ("2026-12-11", "1519"), tpe(12, 12, 10), HOL)
        codes = [t.code for t in load_trades(s, "2026-12-12")]
        self.assertEqual(codes, ["0050", "2330"])


class SellRefreshTests(unittest.TestCase):
    def test_sell_after_close_fills_price_and_return(self):
        s = store_with(Trade("2026-12-09", "1795", "美時", "低檔爆量轉強", "買點", buy_price=119.5))
        t = sell(s, ("2026-12-09", "1795"), "停利", tpe(12, 11, 21), HOL, BARS)
        self.assertEqual((t.sell_date, t.sell_price, t.ret, t.note), ("2026-12-11", 129.5, 8.37, "買點；停利"))
        self.assertEqual(s.read_rows()[1][6:], ["2026/12/11", "129.5", "8.37%", "", "", "", ""])

    def test_intraday_sell_waits_for_close_then_refresh(self):
        s = store_with(Trade("2026-12-09", "1795", "美時", buy_price=119.5))
        t = sell(s, ("2026-12-09", "1795"), "", tpe(12, 14, 10), HOL, BARS)
        self.assertEqual((t.sell_date, t.sell_price, t.ret), ("2026-12-14", None, None))
        self.assertEqual(s.read_rows()[1][7], "待收盤")
        self.assertEqual(refresh_prices(s, tpe(12, 14, 15, 40), HOL, lambda code: BARS_1214), 1)
        t = load_trades(s, "2026-12-14")[0]
        self.assertEqual((t.sell_price, t.ret), (131.0, 9.62))

    def test_sell_rejects_unfilled_and_already_sold(self):
        s = store_with(Trade("2026-12-11", "1519", "華城"),
                       Trade("2026-11-03", "2371", "大同", buy_price=29.15, sell_date="2026-11-18", sell_price=25.25,
                             ret=-13.38))
        with self.assertRaisesRegex(LedgerError, "尚未成交"):
            sell(s, ("2026-12-11", "1519"), "", tpe(12, 12, 10), HOL, BARS)
        with self.assertRaisesRegex(LedgerError, "已賣出"):
            sell(s, ("2026-11-03", "2371"), "", tpe(12, 12, 10), HOL, BARS)

    def test_sell_on_fill_day_also_fills_buy_price(self):
        s = store_with(Trade("2026-12-10", "1795", "美時"))
        t = sell(s, ("2026-12-10", "1795"), "", tpe(12, 11, 20), HOL, BARS)
        self.assertEqual((t.buy_price, t.sell_price, t.ret), (121.0, 129.5, 7.02))

    def test_refresh_fills_buys_and_skips_failing_codes(self):
        s = store_with(Trade("2026-12-10", "1795", "美時"), Trade("2026-12-10", "2330", "台積電"),
                       Trade("2026-12-11", "1519", "華城"))

        def get_bars(code):
            if code == "2330":
                raise OSError("FinMind 402")
            return BARS
        self.assertEqual(refresh_prices(s, tpe(12, 11, 15, 40), HOL, get_bars), 1)
        got = {t.code: t.buy_price for t in load_trades(s, "2026-12-11")}
        self.assertEqual(got, {"1795": 121.0, "2330": None, "1519": None})

    def test_reset_keeps_header(self):
        s = store_with(Trade("2026-12-10", "1795", "美時"))
        reset(s)
        self.assertEqual(s.read_rows(), [HEADER])


class HandEditedSheetTests(unittest.TestCase):
    def test_changed_header_blocks_reads_and_writes(self):
        moved = HEADER[:5] + ["停損價"] + HEADER[5:8]
        s = MemoryStore([moved, ["2026/12/09", "1795", "美時", "", "", "100", "119.5", "", ""]])
        with self.assertRaisesRegex(LedgerError, "表頭"):
            load_trades(s, "2026-12-11")
        with self.assertRaisesRegex(LedgerError, "表頭"):
            buy(s, "1519", "華城", [], "", tpe(12, 11, 20), BARS)
        self.assertEqual(len(s.read_rows()), 2)
        extra = MemoryStore([HEADER + ["心得"], ["2026/12/09", "1795", "美時"]])
        self.assertEqual(len(load_trades(extra, "2026-12-11")), 1)

    def test_locked_rows_are_never_written(self):
        row = ["2026/12/09", "1795", "美時", "", "", "119.5", "2026.12.11?", "", ""]
        s = MemoryStore([HEADER, list(row)])
        with self.assertRaisesRegex(LedgerError, "手動"):
            sell(s, ("2026-12-09", "1795"), "", tpe(12, 11, 21), HOL, BARS)
        self.assertEqual(refresh_prices(s, tpe(12, 11, 21), HOL, lambda c: BARS), 0)
        self.assertEqual(s.read_rows()[1], row)

    def test_writes_only_changed_cells(self):
        s = MemoryStore([HEADER, ["12/10/2026", "1795", "美時 ", "低檔爆量轉強", "手打", "待開盤", "", "", ""]])
        self.assertEqual(refresh_prices(s, tpe(12, 11, 15, 40), HOL, lambda c: BARS), 1)
        self.assertEqual(s.read_rows()[1][:6], ["12/10/2026", "1795", "美時 ", "低檔爆量轉強", "手打", "121"])
        sell(s, ("2026-12-10", "1795"), "出", tpe(12, 11, 21), HOL, BARS)
        self.assertEqual(s.read_rows()[1][:4], ["12/10/2026", "1795", "美時 ", "低檔爆量轉強"])

    def test_refresh_rereads_after_slow_fetch(self):
        s = store_with(Trade("2026-12-10", "2330", "台積電"), Trade("2026-12-10", "1795", "美時"),
                       Trade("2026-11-03", "2371", "大同", buy_price=29.15, sell_date="2026-11-18", sell_price=25.25))

        def slow(code):
            if code == "2330":
                del s.rows[1]   # 抓 K 線時使用者在試算表刪掉 2330 那列
            return BARS
        self.assertEqual(refresh_prices(s, tpe(12, 11, 15, 40), HOL, slow), 1)
        got = {t.code: (t.buy_price, t.sell_price) for t in load_trades(s, "2026-12-11")}
        self.assertEqual(got, {"1795": (121.0, None), "2371": (29.15, 25.25)})

    def test_sell_never_before_buy_after_unscheduled_closure(self):
        bars = {"d": ["2026-12-09", "2026-12-11"], "o": [100.0, 110.0], "h": [101.0, 112.0], "l": [99.0, 101.0],
                "c": [100.5, 102.0], "v": [1, 1]}   # 12/10 颱風休市，假日表不知道
        s = store_with(Trade("2026-12-09", "1795", "美時"))
        sell(s, ("2026-12-09", "1795"), "", tpe(12, 10, 20), HOL, {k: v[:1] for k, v in bars.items()})
        refresh_prices(s, tpe(12, 11, 15, 40), HOL, lambda c: bars)
        t = load_trades(s, "2026-12-11")[0]
        self.assertEqual((t.buy_price, t.sell_date, t.sell_price), (110.0, "2026-12-11", 102.0))

    def test_buy_needs_recent_bars(self):
        s = MemoryStore([HEADER])
        with self.assertRaisesRegex(LedgerError, "查不到"):
            buy(s, "9999", "某股", [], "", tpe(12, 11, 20), {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []})
        old = {k: v[:1] for k, v in BARS.items()}
        old["d"] = ["2025-07-11"]
        with self.assertRaisesRegex(LedgerError, "近期沒有交易"):
            buy(s, "2888", "新光金", [], "", tpe(12, 11, 20), old)
        self.assertEqual(len(s.read_rows()), 1)
        buy(s, "1795", "美時", [], "", tpe(12, 11, 20), BARS)
        self.assertEqual(len(s.read_rows()), 2)

    def test_read_only_store_refuses_writes(self):
        s = ReadOnlyStore(store_with(Trade("2026-12-11", "1519", "華城")), "試算表暫時打不開")
        self.assertEqual(len(load_trades(s, "2026-12-11")), 1)
        for act in (lambda: buy(s, "1795", "美時", [], "", tpe(12, 11, 20), BARS),
                    lambda: cancel(s, ("2026-12-11", "1519"), tpe(12, 12, 10), HOL), lambda: reset(s)):
            with self.assertRaisesRegex(LedgerError, "暫時打不開"):
                act()
        self.assertEqual(len(load_trades(s, "2026-12-11")), 1)

    def test_views_survive_sell_price_without_date(self):
        t = Trade("2026-12-09", "1795", "美時", buy_price=119.5, sell_price=129.5, ret=8.37, row=2, locked=True)
        v = trade_views([t], {"1795": BARS}, tpe(12, 12, 10), HOL)[0]
        self.assertEqual((v["days"], v["locked"]), (None, True))


class ViewTests(unittest.TestCase):
    def test_should_handle(self):
        self.assertFalse(should_handle({"type": "buy", "seq": 3}, 3))
        self.assertTrue(should_handle({"seq": 4}, 3))
        self.assertFalse(should_handle(None, 0))
        self.assertFalse(should_handle({"type": "buy"}, 0))

    def test_trade_views_for_holding(self):
        trades = [Trade("2026-12-10", "1795", "美時", "低檔爆量轉強", buy_price=121.0, row=2),
                  Trade("2026-12-11", "1519", "華城", row=3)]
        v = trade_views(trades, {"1795": BARS}, tpe(12, 11, 20), HOL)
        self.assertEqual(v[0]["id"], "2026-12-10|1795")
        self.assertEqual((v[0]["status"], v[0]["buy_date"], v[0]["last"], v[0]["ret"], v[0]["days"]),
                         ("open", "2026-12-11", 129.5, 7.02, 1))
        self.assertEqual((v[1]["status"], v[1]["fill_date"], v[1]["ret"], v[1]["last"], v[1]["days"]),
                         ("pending_open", "2026-12-14", None, None, None))

    def test_trade_views_for_closed(self):
        t = Trade("2026-12-09", "1795", "美時", buy_price=119.5, sell_date="2026-12-11", sell_price=129.5, ret=8.37)
        v = trade_views([t], {"1795": BARS}, tpe(12, 12, 10), HOL)[0]
        self.assertEqual((v["status"], v["ret"], v["days"], v["buy_date"]), ("closed", 8.37, 2, "2026-12-10"))

    def test_trade_views_closed_without_bars_counts_trading_days(self):
        t = Trade("2026-12-04", "1795", "美時", buy_price=119.5, sell_date="2026-12-11", sell_price=129.5, ret=8.37)
        v = trade_views([t], {}, tpe(12, 12, 10), {"2026-12-09"})[0]
        self.assertEqual((v["buy_date"], v["days"], v["last"]), (None, 4, 129.5))



IND = {"1795": ("生技醫療業", "製藥：中、西藥製劑"), "2330": ("半導體業", "半導體：IC/晶圓製造")}


def lookup(code):
    return IND.get(code, ("", ""))


def astuple_ind(t):
    return (t.industry, t.chain)


class IndustryTests(unittest.TestCase):
    def test_buy_writes_industry(self):
        s = MemoryStore([HEADER])
        buy(s, "1795", "美時", ["低檔爆量轉強"], "", tpe(12, 15, 10), BARS, *IND["1795"])
        t = load_trades(s, "2026-12-15")[0]
        self.assertEqual((t.industry, t.chain), IND["1795"])

    def test_fill_industry_fills_blank_rows_only(self):
        s = store_with(Trade("2026-12-15", "1795", "美時"),
                       Trade("2026-12-15", "2330", "台積電", industry="手動填的", chain=""))
        self.assertEqual(fill_industry(s, "2026-12-15", lookup), 2)
        a, b = load_trades(s, "2026-12-15")
        self.assertEqual((a.industry, a.chain), IND["1795"])
        self.assertEqual((b.industry, b.chain), ("手動填的", IND["2330"][1]))   # 自己填的不覆寫，空白的那格照補
        self.assertEqual(fill_industry(s, "2026-12-15", lookup), 0)

    def test_fill_industry_fills_industry_missed_at_buy(self):
        # 買進時 FinMind 剛好失敗：只寫到產業鏈，產業留白 → 之後補得到
        s = store_with(Trade("2026-12-15", "1795", "美時", chain="製藥：中、西藥製劑"))
        self.assertEqual(fill_industry(s, "2026-12-15", lookup), 1)
        self.assertEqual(astuple_ind(load_trades(s, "2026-12-15")[0]), IND["1795"])

    def test_needs_industry_only_when_a_blank_cell_can_be_filled(self):
        half = Trade("2026-12-15", "1795", "美時", row=2, chain="製藥：中、西藥製劑")
        self.assertTrue(needs_industry(half, lookup))
        self.assertFalse(needs_industry(Trade("2026-12-15", "1795", "美時", row=2, industry="生技醫療業", chain="x"), lookup))
        self.assertFalse(needs_industry(Trade("2026-12-15", "0050", "元大台灣50", row=2), lookup))   # 查不到
        self.assertFalse(needs_industry(Trade("2026-12-15", "1795", "美時", row=2, locked=True), lookup))
        self.assertFalse(needs_industry(half, lambda c: ("", "製藥：中、西藥製劑")))   # 還是查不到產業：不必寫

    def test_fill_industry_skips_unknown_and_locked(self):
        s = store_with(Trade("2026-12-15", "0050", "元大台灣50"))
        s.append_row(["2026/12/15", "2330", "台積電", "", "", "abc", "", "", ""])   # 手動改壞的列
        before = s.read_rows()
        self.assertEqual(fill_industry(s, "2026-12-15", lookup), 0)
        self.assertEqual(s.read_rows(), before)

    def test_sell_and_refresh_keep_industry(self):
        s = MemoryStore([HEADER])
        buy(s, "1795", "美時", [], "", tpe(12, 11, 20), BARS, *IND["1795"])
        refresh_prices(s, tpe(12, 14, 16), HOL, lambda c: BARS_1214)
        sell(s, ("2026-12-11", "1795"), "", tpe(12, 14, 20), HOL, BARS_1214)
        t = load_trades(s, "2026-12-14")[0]
        self.assertEqual((t.buy_price, t.sell_price), (130.0, 131.0))
        self.assertEqual((t.industry, t.chain), IND["1795"])

    def test_views_carry_industry(self):
        t = Trade("2026-12-11", "1795", "美時", row=2, industry="生技醫療業", chain="製藥：中、西藥製劑")
        v = trade_views([t], {}, tpe(12, 11, 20), HOL)[0]
        self.assertEqual((v["industry"], v["chain"]), ("生技醫療業", "製藥：中、西藥製劑"))


if __name__ == "__main__":
    unittest.main()



def sbars(*days):
    """(日期, 開, 高, 低, 收) → K 棒 dict。"""
    return {"d": [d[0] for d in days], "o": [d[1] for d in days], "h": [d[2] for d in days],
            "l": [d[3] for d in days], "c": [d[4] for d in days], "v": [1] * len(days)}


D15 = ("2026-12-15", 105.0, 106.0, 101.0, 102.0)
D16_HIT = ("2026-12-16", 102.0, 103.0, 98.0, 99.0)
KEY = ("2026-12-14", "2330")


def holding(**kw):
    kw = {"name": "台積電", "buy_price": 105.0, "stop": 100.0, "stop_from": "2026-12-15", **kw}
    return Trade("2026-12-14", "2330", **kw)


class StopTests(unittest.TestCase):
    def test_parse_stop(self):
        self.assertEqual(parse_stop("100"), 100.0)
        self.assertEqual(parse_stop(" 1,050 "), 1050.0)
        self.assertIsNone(parse_stop(""))
        for bad in ("abc", "0", "-5"):
            with self.assertRaises(LedgerError):
                parse_stop(bad)

    def test_buy_with_stop_starts_on_fill_day(self):
        s = MemoryStore([HEADER])
        buy(s, "2330", "台積電", [], "", tpe(12, 14, 20), BARS, stop=100.0, holidays=set())
        self.assertEqual(s.read_rows()[1][11:], ["100", "2026/12/15"])

    def test_buy_refuses_stop_not_below_last_close(self):
        s = MemoryStore([HEADER])
        with self.assertRaises(LedgerError) as e:
            buy(s, "2330", "台積電", [], "", tpe(12, 14, 20), BARS, stop=129.5, holidays=set())
        self.assertIn("要低於最新收盤價", str(e.exception))
        self.assertEqual(s.read_rows(), [HEADER])

    def test_set_stop_writes_only_l_and_m_from_next_trading_day(self):
        s = store_with(holding(stop=None, stop_from=None, note="原備註", industry="半導體業"))
        before = s.read_rows()[1]
        b = sbars(("2026-12-15", 105.0, 112.0, 104.0, 111.0), ("2026-12-16", 111.0, 116.0, 105.0, 115.0))
        set_stop(s, KEY, 110.0, tpe(12, 16, 20), set(), b)
        after = s.read_rows()[1]
        self.assertEqual(after[:11], before[:11])
        self.assertEqual(after[11:], ["110", "2026/12/17"])

    def test_set_stop_none_clears(self):
        s = store_with(holding())
        set_stop(s, KEY, None, tpe(12, 16, 20), set(), sbars(D15, ("2026-12-16", 102.0, 103.0, 100.5, 101.0)))
        self.assertEqual(s.read_rows()[1][11:], ["", ""])

    def test_change_after_touch_records_the_stop_out(self):
        for new in (95.0, None):   # 碰到停損後才想放寬或清除：照原停損出場，不改
            s = store_with(holding())
            t = set_stop(s, KEY, new, tpe(12, 16, 20), set(), sbars(D15, D16_HIT))
            self.assertEqual((t.sell_date, t.sell_price), ("2026-12-16", 100.0))
            row = s.read_rows()[1]
            self.assertEqual(row[6:9] + row[11:], ["2026/12/16", "100", "-4.76%", "100", "2026/12/15"])
            self.assertIn("停損 100 觸發", row[4])

    def test_in_effect_stop_cannot_change_before_todays_bar(self):
        s = store_with(holding())
        before = s.read_rows()
        with self.assertRaises(LedgerError) as e:
            set_stop(s, KEY, 95.0, tpe(12, 16, 11), set(), sbars(D15))   # 盤中：今天的 K 棒還沒出來
        self.assertIn("今天仍有效", str(e.exception))
        self.assertEqual(s.read_rows(), before)

    def test_not_yet_effective_stop_can_change_anytime(self):
        s = store_with(holding(stop_from="2026-12-17"))
        set_stop(s, KEY, 95.0, tpe(12, 16, 11), set(), sbars(D15))
        self.assertEqual(s.read_rows()[1][11:], ["95", "2026/12/17"])

    def test_set_stop_needs_bars(self):
        s = store_with(holding(stop=None, stop_from=None))
        for bars in (None, {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []}):
            with self.assertRaises(LedgerError) as e:
                set_stop(s, KEY, 500.0, tpe(12, 16, 20), set(), bars)
            self.assertIn("查不到最新股價", str(e.exception))

    def test_set_stop_refused_after_sell_pressed(self):
        s = store_with(holding(sell_date="2026-12-16"))
        with self.assertRaises(LedgerError):
            set_stop(s, KEY, 99.0, tpe(12, 16, 20), set(), None)

    def test_raised_stop_ignores_lows_before_it_takes_effect(self):
        s = store_with(holding(stop=None, stop_from=None))
        b = sbars(("2026-12-15", 105.0, 112.0, 104.0, 111.0), ("2026-12-16", 111.0, 116.0, 105.0, 115.0))
        set_stop(s, KEY, 110.0, tpe(12, 16, 20), set(), b)
        self.assertEqual(refresh_prices(s, tpe(12, 16, 21), set(), lambda c: b), 0)
        b17 = sbars(*zip(*[b[k] for k in "dohlc"]), ("2026-12-17", 114.0, 115.0, 109.0, 112.0))
        self.assertEqual(refresh_prices(s, tpe(12, 17, 15), set(), lambda c: b17), 1)
        t = load_trades(s, "2026-12-17")[0]
        self.assertEqual((t.sell_date, t.sell_price), ("2026-12-17", 110.0))

    def test_refresh_triggers_stop_once(self):
        s = store_with(holding(note="原備註", industry="半導體業"))
        b = sbars(D15, D16_HIT)
        self.assertEqual(refresh_prices(s, tpe(12, 16, 15), set(), lambda c: b), 1)
        row = s.read_rows()[1]
        self.assertEqual(row[4:9], ["'原備註；停損 100 觸發", "105", "2026/12/16", "100", "-4.76%"])
        self.assertEqual(row[9], "'半導體業")
        self.assertEqual(refresh_prices(s, tpe(12, 16, 16), set(), lambda c: b), 0)
        self.assertEqual(s.read_rows()[1][4].count("停損"), 1)

    def test_stop_beats_pending_close_sell(self):
        s = store_with(holding(sell_date="2026-12-16"))
        refresh_prices(s, tpe(12, 16, 15), set(), lambda c: sbars(D15, D16_HIT))
        self.assertEqual(load_trades(s, "2026-12-16")[0].sell_price, 100.0)

    def test_manual_stop_gets_next_trading_day_and_no_backfill(self):
        s = store_with(holding(stop=None, stop_from=None))
        s.update_range(2, 11, ["100", ""])
        self.assertEqual(fill_stop_from(s, "2026-12-16", set()), 1)
        self.assertEqual(s.read_rows()[1][11:], ["100", "2026/12/17"])
        self.assertEqual(fill_stop_from(s, "2026-12-16", set()), 0)
        self.assertEqual(refresh_prices(s, tpe(12, 16, 15), set(), lambda c: sbars(D15, D16_HIT)), 0)

    def test_views_carry_stop(self):
        b = sbars(D15, D16_HIT)
        open_v, done_v = trade_views([holding(), holding(sell_date="2026-12-16", sell_price=100.0)],
                                     {"2330": b}, tpe(12, 16, 20), set())
        self.assertEqual((open_v["stop"], open_v["stop_from"], open_v["stop_exit"]), (100.0, "2026-12-15", False))
        self.assertTrue(done_v["stop_exit"])
