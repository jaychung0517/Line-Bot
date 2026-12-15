"""模擬下單：股價、名稱、假日、漲跌（patch _get_json，不連網）。"""
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sim.prices as P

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
        def fake(url, headers=None):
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

    def test_changes_one_market_down(self):
        def fake(url, headers=None):
            if "twse" in url:
                raise OSError("down")
            return [{"SecuritiesCompanyCode": "6488", "Close": "8.57", "Change": "-0.37"}]
        with mock.patch.object(P, "_get_json", fake):
            self.assertEqual(set(P.fetch_changes()), {"6488"})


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
