"""模擬下單：股價、名稱、假日、漲跌（patch _get_json，不連網）。"""
from pathlib import Path
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sim.prices as P
from sim.rules import TPE

FINMIND = {"msg": "success", "status": 200, "data": [
    {"date": "2026-12-09", "stock_id": "1519", "Trading_Volume": 799692, "open": 505.0, "max": 513.0, "min": 491.0,
     "close": 492.5},
    {"date": "2026-12-10", "stock_id": "1519", "Trading_Volume": 0, "open": 0, "max": 0, "min": 0, "close": 492.5},
    {"date": "2026-12-11", "stock_id": "1519", "Trading_Volume": 9725843, "open": 473.0, "max": 488.0, "min": 470.0,
     "close": 483.0},
]}


class BarsTests(unittest.TestCase):
    def test_finmind_bars_filtered_and_in_lots(self):
        seen = []

        def fake(url, headers=None):
            seen.append((url, headers))
            return FINMIND
        with mock.patch.object(P, "_get_json", fake):
            b = P.fetch_bars("1519", "2026-12-11", years=1, token="T")
        self.assertEqual(b["d"], ["2026-12-09", "2026-12-11"])
        self.assertEqual((b["o"][1], b["h"][1], b["l"][1], b["c"][1], b["v"][1]), (473.0, 488.0, 470.0, 483.0, 9726))
        self.assertIn("start_date=2025-08-13", seen[0][0])
        self.assertIn("end_date=2026-12-11", seen[0][0])
        self.assertNotIn("T", seen[0][0].split("?")[1].replace("TaiwanStockPrice", ""))
        self.assertEqual(seen[0][1], {"Authorization": "Bearer T"})

    def test_failure_without_fallback_gives_empty_bars(self):
        def boom(url, headers=None):
            raise OSError("402")
        with mock.patch.object(P, "_get_json", boom), mock.patch.object(P, "_yf_bars", lambda *a: None):
            b = P.fetch_bars("9999", "2026-12-11")
        self.assertEqual(b, {"d": [], "o": [], "h": [], "l": [], "c": [], "v": []})

    def test_invalid_code_does_not_hit_network(self):
        def boom(*a, **k):
            raise AssertionError("不應連網")
        with mock.patch.object(P, "_get_json", boom), mock.patch.object(P, "_yf_bars", boom):
            for code in ("", " ", "abc", "12", "2330.TW"):
                self.assertEqual(P.fetch_bars(code, "2026-12-11")["d"], [])

    def test_intraday_fallback_bar_is_not_a_close(self):
        from datetime import datetime
        from sim.rules import TPE
        alt = {"d": ["2026-12-10", "2026-12-11"], "o": [1.0, 2.0], "h": [1.0, 2.0], "l": [1.0, 2.0], "c": [1.0, 2.0],
               "v": [1, 1]}
        with mock.patch.object(P, "_get_json", lambda url, headers=None: {"data": []}), \
                mock.patch.object(P, "_yf_bars", lambda *a: {k: list(v) for k, v in alt.items()}):
            during = P.fetch_bars("6669", "2026-12-11", now=datetime(2026, 12, 11, 10, 0, tzinfo=TPE))
            after = P.fetch_bars("6669", "2026-12-11", now=datetime(2026, 12, 11, 15, 0, tzinfo=TPE))
        self.assertEqual((during["d"], during["c"]), (["2026-12-10"], [1.0]))
        self.assertEqual(after["d"], ["2026-12-10", "2026-12-11"])

    def test_empty_finmind_falls_back_to_yfinance(self):
        alt = {"d": ["2026-12-11"], "o": [1.0], "h": [1.0], "l": [1.0], "c": [1.0], "v": [1]}
        with mock.patch.object(P, "_get_json", lambda url, headers=None: {"msg": "success", "data": []}), \
                mock.patch.object(P, "_yf_bars", lambda *a: alt):
            self.assertEqual(P.fetch_bars("6669", "2026-12-11"), alt)


def fm_rows(code, days):
    return {"msg": "success", "data": [
        {"date": d, "stock_id": code, "Trading_Volume": 1000000, "open": 10.0, "max": 11.0, "min": 9.0, "close": 10.5}
        for d in days]}


TWSE_FIELDS = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價",
               "漲跌(+/-)", "漲跌價差"]
TPEX_FIELDS = ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "均價", "成交股數", "成交金額(元)"]


def twse_day(*rows):
    return {"stat": "OK", "tables": [{"title": "大盤統計資訊", "fields": ["指數", "收盤指數"], "data": []},
                                     {"title": "每日收盤行情", "fields": TWSE_FIELDS, "data": list(rows)}]}


def tpex_day(ymd, *rows):
    return {"date": ymd, "stat": "ok", "tables": [{"title": "上櫃股票行情", "fields": TPEX_FIELDS, "data": list(rows)},
                                                  {"title": "管理股票", "fields": TPEX_FIELDS, "data": []}]}


NO_DATA = {"stat": "很抱歉，沒有符合條件的資料!"}
ROW_2374 = ["2374", "佳能", "18,505,122", "12,782", "977,685,940", "54.20", "54.90", "50.10", "53.80",
            "<p style= color:green>-</p>", "0.90"]
ROW_6620 = ["6620", "漢達", "91.30", "-2.20 ", "92.60", "97.80", "86.30", "92.45", "3,887,161", "359,384,363"]
AFTER = datetime(2026, 12, 16, 16, 0, tzinfo=TPE)


class ExchangeBarTests(unittest.TestCase):
    """FinMind 還沒有最近一個收盤日的 K 棒 → 用交易所每日收盤行情補上（上市 MI_INDEX、上櫃收盤行情）。"""

    def setUp(self):
        P._DAY_TABLES.clear()

    def run_fake(self, code, fm_days, routes, now=AFTER, end="2026-12-16"):
        seen = []

        def fake(url, headers=None):
            seen.append(url)
            if "finmindtrade" in url:
                return fm_rows(code, fm_days)
            for key, val in routes.items():
                if key in url:
                    if isinstance(val, Exception):
                        raise val
                    return val
            raise AssertionError(f"沒預期的網址 {url}")
        with mock.patch.object(P, "_get_json", fake), mock.patch.object(P, "_yf_bars", lambda *a: None):
            bars = P.fetch_bars(code, end, now=now)
        return bars, [u for u in seen if "finmindtrade" not in u]

    def test_twse_bar_added_when_finmind_lags(self):
        bars, seen = self.run_fake("2374", ["2026-12-12", "2026-12-15"],
                                   {"MI_INDEX?date=20261216": twse_day(ROW_2374)})
        self.assertEqual(bars["d"], ["2026-12-12", "2026-12-15", "2026-12-16"])
        self.assertEqual([bars[k][-1] for k in "ohlcv"], [54.2, 54.9, 50.1, 53.8, 18505])
        self.assertEqual(len(seen), 1)

    def test_tpex_bar_added_when_finmind_lags(self):
        bars, _ = self.run_fake("6620", ["2026-12-15"], {"MI_INDEX?date=20261216": twse_day(ROW_2374),
                                                         "stk_quote_result": tpex_day("20261216", ROW_6620)})
        self.assertEqual(bars["d"], ["2026-12-15", "2026-12-16"])
        self.assertEqual([bars[k][-1] for k in "ohlcv"], [92.6, 97.8, 86.3, 91.3, 3887])

    def test_tpex_table_of_another_day_is_not_used(self):
        # 櫃買還沒出今天的行情時，網址的日期會被忽略、回傳前一天的表
        bars, _ = self.run_fake("6620", ["2026-12-15"], {"MI_INDEX?date=20261216": twse_day(),
                                                         "stk_quote_result": tpex_day("20261215", ROW_6620)})
        self.assertEqual(bars["d"], ["2026-12-15"])

    def test_no_trade_row_is_not_a_bar(self):
        dead = ["2374", "佳能", "0", "0", "0", "--", "--", "--", "--", "<p> </p>", "0.00"]
        bars, _ = self.run_fake("2374", ["2026-12-15"], {"MI_INDEX?date=20261216": twse_day(dead),
                                                         "stk_quote_result": tpex_day("20261216")})
        self.assertEqual(bars["d"], ["2026-12-15"])

    def test_no_exchange_call_when_finmind_is_current_or_before_close(self):
        bars, seen = self.run_fake("2374", ["2026-12-15", "2026-12-16"], {})
        self.assertEqual((bars["d"][-1], seen), ("2026-12-16", []))
        bars, seen = self.run_fake("2374", ["2026-12-15"], {}, now=datetime(2026, 12, 16, 11, 0, tzinfo=TPE))
        self.assertEqual((bars["d"][-1], seen), ("2026-12-15", []))
        # 週一早上：最近收盤日是上週五
        bars, seen = self.run_fake("2374", ["2026-12-11"], {}, now=datetime(2026, 12, 14, 9, 0, tzinfo=TPE),
                                   end="2026-12-14")
        self.assertEqual((bars["d"][-1], seen), ("2026-12-11", []))

    def test_missing_trading_day_in_between_is_not_bridged(self):
        # FinMind 停在 12/11（五），12/14、12/15 都有開盤 → 不能只補 12/16 留下缺口
        bars, _ = self.run_fake("2374", ["2026-12-11"], {"MI_INDEX?date=20261214": twse_day(ROW_2374),
                                                         "MI_INDEX?date=20261216": twse_day(ROW_2374)})
        self.assertEqual(bars["d"], ["2026-12-11"])

    def test_holiday_in_between_is_skipped(self):
        bars, _ = self.run_fake("2374", ["2026-12-14"], {"MI_INDEX?date=20261215": NO_DATA,
                                                         "MI_INDEX?date=20261216": twse_day(ROW_2374)})
        self.assertEqual(bars["d"], ["2026-12-14", "2026-12-16"])

    def test_exchange_failure_keeps_finmind_bars(self):
        bars, _ = self.run_fake("2374", ["2026-12-15"], {"MI_INDEX": OSError("timeout"),
                                                         "stk_quote_result": OSError("525")})
        self.assertEqual(bars["d"], ["2026-12-15"])

    def test_market_table_fetched_once_for_many_codes(self):
        row_2405 = ["2405", "輔信", "1", "1", "1", "12.75", "13.25", "12.40", "12.90", "<p>-</p>", "0.20"]
        routes = {"MI_INDEX?date=20261216": twse_day(ROW_2374, row_2405)}
        _, seen1 = self.run_fake("2374", ["2026-12-15"], routes)
        bars, seen2 = self.run_fake("2405", ["2026-12-15"], routes)
        self.assertEqual((len(seen1), seen2, bars["c"][-1]), (1, [], 12.9))


class MarketTests(unittest.TestCase):
    def test_names(self):
        data = {"data": [{"stock_id": "2330", "stock_name": "台積電"}, {"stock_id": "2330", "stock_name": "台積電"},
                         {"stock_id": "1519", "stock_name": "華城"}]}
        with mock.patch.object(P, "_get_json", lambda url, headers=None: data):
            self.assertEqual(P.fetch_names(), {"2330": "台積電", "1519": "華城"})

    def test_holidays_rule_and_year(self):
        seen = []
        data = {"stat": "ok", "data": [
            ["2027-01-01", "中華民國開國紀念日", "依規定放假1日。"],
            ["2027-01-04", "國曆新年開始交易日", "國曆新年開始交易。"],
            ["2027-02-01", "農曆春節前最後交易日", "農曆春節前最後交易。\r\n2月2日及2月3日市場無交易，僅辦理結算交割作業。"],
            ["2027-02-02", "市場無交易，僅辦理結算交割作業。", ""],
            ["2027-03-01", "和平紀念日", "於3月1日（星期一）補假1日。"],
        ]}

        def fake(url, headers=None):
            seen.append(url)
            return data
        with mock.patch.object(P, "_get_json", fake):
            got = P.fetch_holidays(2027)
        self.assertEqual(got, {"2027-01-01", "2027-02-02", "2027-03-01"})
        self.assertIn("date=20270101", seen[0])

    def test_holiday_table_tells_empty_from_failure(self):
        with mock.patch.object(P, "_get_json", lambda url, headers=None: {"stat": "ok", "data": []}):
            self.assertEqual(P.holiday_table(2028), set())
        def boom(url, headers=None):
            raise OSError("down")
        with mock.patch.object(P, "_get_json", boom):
            self.assertIsNone(P.holiday_table(2028))

    def test_holidays_failure_is_empty(self):
        def boom(url, headers=None):
            raise OSError("down")
        with mock.patch.object(P, "_get_json", boom):
            self.assertEqual(P.fetch_holidays(2026), set())
        with mock.patch.object(P, "_get_json", lambda url, headers=None: {"stat": "很抱歉"}):
            self.assertEqual(P.fetch_holidays(2026), set())

    def test_changes_from_both_markets(self):
        def fake(url, headers=None, timeout=None):
            if "twse" in url:
                return [{"Code": "1519", "ClosingPrice": "483.00", "Change": "+10.00"},
                        {"Code": "9999", "ClosingPrice": "", "Change": "X"}]
            return [{"SecuritiesCompanyCode": "6488", "Close": "8.57", "Change": "-0.37 "},
                    {"SecuritiesCompanyCode": "1234", "Close": "10", "Change": "除息"}]
        with mock.patch.object(P, "_get_json", fake):
            got = P.fetch_changes()
        self.assertEqual(round(got["1519"], 2), 2.11)
        self.assertEqual(round(got["6488"], 2), -4.14)
        self.assertEqual(set(got), {"1519", "6488"})

    def test_twse_changes_use_same_day_close_report(self):
        # openapi STOCK_DAY_ALL 晚上還是前一天的（2026-12-15 19:30 實測）；每日收盤行情 MI_INDEX 收盤後就有
        fields = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價",
                  "漲跌(+/-)", "漲跌價差", "最後揭示買價"]
        rows = [["2405", "輔信", "", "", "", "11.95", "13.25", "11.95", "13.10", "<p style= color:red>+</p>", "1.00", ""],
                ["1708", "東鹼", "", "", "", "42.50", "42.55", "40.50", "41.60", "<p style= color:green>-</p>", "0.95", ""],
                ["9998", "平盤", "", "", "", "10.00", "10.00", "10.00", "10.00", "<p> </p>", "0.00", ""],
                ["9997", "沒成交", "", "", "", "--", "--", "--", "--", "<p> </p>", "0.00", ""],
                ["9996", "除權息", "", "", "", "20.00", "20.00", "20.00", "20.00", "<p>X</p>", "0.00", ""]]
        seen = []

        def fake(url, headers=None, timeout=None):
            seen.append(url)
            if "MI_INDEX" in url:
                if "date=20261215" in url:
                    return {"stat": "OK", "tables": [{"title": "指數", "fields": ["指數"], "data": []},
                                                     {"title": "每日收盤行情", "fields": fields, "data": rows}]}
                return {"stat": "很抱歉，沒有符合條件的資料!"}
            if "STOCK_DAY_ALL" in url:
                return [{"Code": "2405", "ClosingPrice": "12.10", "Change": "-0.30"}]   # 前一天的，不能用
            return [{"SecuritiesCompanyCode": "6488", "Close": "8.57", "Change": "-0.37"}]
        with mock.patch.object(P, "_get_json", fake):
            got = P.fetch_changes(now=datetime(2026, 12, 15, 19, 30, tzinfo=TPE))
        self.assertEqual(round(got["2405"], 2), 8.26)
        self.assertEqual(round(got["1708"], 2), -2.23)
        self.assertEqual(got["9998"], 0.0)
        self.assertNotIn("9997", got)
        self.assertNotIn("9996", got)
        self.assertIn("6488", got)
        self.assertFalse(any("STOCK_DAY_ALL" in u for u in seen))

    def test_close_report_before_settle_starts_from_previous_weekday(self):
        seen = []

        def fake(url, headers=None, timeout=None):
            seen.append(url)
            return {"stat": "很抱歉，沒有符合條件的資料!"} if "MI_INDEX" in url else []
        with mock.patch.object(P, "_get_json", fake):
            P.fetch_changes(now=datetime(2026, 12, 14, 11, 0, tzinfo=TPE))   # 週一盤中
        dates = [u.split("date=")[1][:8] for u in seen if "MI_INDEX" in u]
        self.assertEqual(dates[:2], ["20261211", "20261210"])   # 跳過週末
        self.assertEqual(len(dates), 5)
        self.assertTrue(any("STOCK_DAY_ALL" in u for u in seen))   # 都沒有 → 退回 openapi

    def test_changes_one_market_down(self):
        def fake(url, headers=None, timeout=None):
            if "twse" in url:
                raise OSError("down")
            return [{"SecuritiesCompanyCode": "6488", "Close": "8.57", "Change": "-0.37"}]
        with mock.patch.object(P, "_get_json", fake):
            self.assertEqual(set(P.fetch_changes()), {"6488"})


    # ── 上櫃漲跌幅：openapi 常逾時，改用收盤行情網頁版；日期要和證交所同一天 ──
    TPEX_ROWS = [{"Date": "1151216", "SecuritiesCompanyCode": "6620", "Close": "91.30", "Change": "-2.20 "},
                 {"Date": "1151216", "SecuritiesCompanyCode": "4105", "Close": "87.10", "Change": "+0.10"}]

    def tpex_page(self, ymd):
        return tpex_day(ymd, ["6620", "漢達", "91.30", "-2.20 ", "92.60", "97.80", "86.30", "92.45", "3,887,161", "1"],
                        ["4105", "東洋", "87.10", "+0.10", "87.50", "87.80", "86.30", "87.03", "1,121,046", "1"],
                        ["00870B", "債", " ---", "--- ", "---", "---", "---", "27.27", "0", "0"],
                        ["9995", "除息", "20.00", "除息", "20.00", "20.00", "20.00", "20.00", "1,000", "1"])

    def run_tpex(self, day, openapi, page):
        seen = []

        def fake(url, headers=None, timeout=None):
            seen.append((url, timeout))
            src = openapi if "openapi" in url else page
            if isinstance(src, Exception):
                raise src
            return src
        with mock.patch.object(P, "_get_json", fake):
            return P.tpex_changes(day), seen

    def test_tpex_changes_from_openapi_on_the_same_day(self):
        got, seen = self.run_tpex("2026-12-16", self.TPEX_ROWS, AssertionError("不該再抓"))
        self.assertEqual({k: round(v, 2) for k, v in got.items()}, {"6620": -2.35, "4105": 0.11})
        self.assertEqual([t for _, t in seen], [P.TPEX_TIMEOUT])

    def test_tpex_changes_fall_back_to_quote_page(self):
        got, seen = self.run_tpex("2026-12-16", OSError("525"), self.tpex_page("20261216"))
        self.assertEqual({k: round(v, 2) for k, v in got.items()}, {"6620": -2.35, "4105": 0.11})
        self.assertEqual([t for _, t in seen], [P.TPEX_TIMEOUT, P.TPEX_TIMEOUT])

    def test_tpex_changes_of_another_day_are_not_used(self):
        stale = [dict(r, Date="1151215") for r in self.TPEX_ROWS]
        got, _ = self.run_tpex("2026-12-16", stale, self.tpex_page("20261215"))
        self.assertEqual(got, {})
        got, _ = self.run_tpex("2026-12-16", stale, self.tpex_page("20261216"))   # openapi 還沒更新、網頁版有
        self.assertEqual(set(got), {"6620", "4105"})

    def test_tpex_changes_without_twse_day_take_latest(self):
        got, _ = self.run_tpex(None, [dict(r, Date="1151215") for r in self.TPEX_ROWS], AssertionError("不該再抓"))
        self.assertEqual(set(got), {"6620", "4105"})

    def test_twse_changes_tell_their_day(self):
        def report(url, headers=None, timeout=None):
            if "date=20261216" in url:
                return twse_day(ROW_2374)
            raise AssertionError(url)
        with mock.patch.object(P, "_get_json", report):
            day, got = P.twse_changes(now=AFTER)
        self.assertEqual((day, round(got["2374"], 2)), ("2026-12-16", -1.65))

        def openapi(url, headers=None, timeout=None):
            if "MI_INDEX" in url:
                raise OSError("down")
            return [{"Date": "1151215", "Code": "1519", "ClosingPrice": "483.00", "Change": "+10.00"}]
        with mock.patch.object(P, "_get_json", openapi):
            day, got = P.twse_changes(now=AFTER)
        self.assertEqual((day, set(got)), ("2026-12-15", {"1519"}))


INFO = [
    {"industry_category": "半導體業", "stock_id": "2330", "stock_name": "台積電", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "電子工業", "stock_id": "2330", "stock_name": "台積電", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "其他電子類", "stock_id": "6180", "stock_name": "橘子", "type": "tpex", "date": "2024-01-02"},
    {"industry_category": "光電業", "stock_id": "3019", "stock_name": "亞光", "type": "twse", "date": "2020-01-02"},
    {"industry_category": "電腦及週邊設備業", "stock_id": "3019", "stock_name": "亞光", "type": "twse", "date": "2024-05-02"},
    {"industry_category": "其他", "stock_id": "9999", "stock_name": "測", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "光電業", "stock_id": "9999", "stock_name": "測", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "ETF", "stock_id": "0050", "stock_name": "元大台灣50", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "存託憑證", "stock_id": "9105", "stock_name": "泰金寶-DR", "type": "twse", "date": "2024-01-02"},
    {"industry_category": "生技醫療業", "stock_id": "6589", "stock_name": "台康生技", "type": "emerging", "date": "2025-01-02"},
    {"industry_category": "化學生技醫療", "stock_id": "6589", "stock_name": "台康生技", "type": "tpex", "date": "2024-01-02"},
]


class IndustryTests(unittest.TestCase):
    def test_industry_map_follows_research_rules(self):
        m = P.industry_map(INFO)
        self.assertEqual(m["2330"], "半導體業")          # 有細類就去掉母類「電子工業」
        self.assertEqual(m["6180"], "其他電子業")        # 同義名稱合併（與研究相同）
        self.assertEqual(m["3019"], "電腦及週邊設備業")  # 取最新日期
        self.assertEqual(m["9999"], "光電業")            # 同日優先非「其他」
        self.assertEqual(m["0050"], "ETF")
        self.assertEqual(m["9105"], "存託憑證")
        self.assertEqual(m["6589"], "化學生技醫療")      # 上市櫃那列優先於興櫃

    def test_fetch_stock_info_returns_names_and_industries(self):
        with mock.patch.object(P, "_get_json", return_value={"data": INFO}):
            names, inds = P.fetch_stock_info("tok")
        self.assertEqual((names["2330"], inds["2330"]), ("台積電", "半導體業"))
        with mock.patch.object(P, "_get_json", side_effect=OSError("down")):
            self.assertEqual(P.fetch_stock_info(), ({}, {}))


if __name__ == "__main__":
    unittest.main()
