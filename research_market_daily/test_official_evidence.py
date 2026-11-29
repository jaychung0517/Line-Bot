"""Regression tests for dated publication evidence."""
import unittest

from .official_evidence import annual, issuer_movement, monthly


class PublicationTests(unittest.TestCase):
    def test_annual_requires_complete_calendrical_grid(self):
        text = "# Daily TAIEX in 2020\n"
        for day in range(1,32):
            cells = ["-"] * 12
            if day == 4:
                cells[0] = "1,234.56"
            text += f"L{day+20}: {day} | " + " | ".join(cells) + "\n"
        item = {"period":"2020","text":text,
                "url":"https://www.twse.com.tw/downloads/zh/about/company/factbook/2021/2.03.html"}
        self.assertEqual(list(annual(item)), ["2020-01-04"])
        item["text"] = text.split("L51:")[0]
        with self.assertRaises(ValueError):
            annual(item)

    def test_monthly_separates_positive_transaction_rows_from_index_bars(self):
        item = {"period":"2026-09","kind":"session","text":"成交筆數\nL22: 115/09/01 | 10 | 20 | 3 | 100.00 | -1",
                "url":"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date=20260901"}
        self.assertEqual(str(monthly(item)["2026-09-01"]),"100.00")
        item["text"] += "\nL23: 115/10/01 | 11 | 22 | 3 | 100.01"
        with self.assertRaises(ValueError):
            monthly(item)

    def test_listing_comes_from_contemporaneously_dated_event_table(self):
        item = {"period":"2016","kind":"listing",
                "text":"# New Listings for Stock in 2016\nL20: 4545 | Issuer | 70 | 100 | 01/06\nCopyright",
                "url":"https://www.twse.com.tw/downloads/zh/about/company/factbook/2017/1.06.html"}
        self.assertEqual(next(issuer_movement(item))[:4],["4545","listing","2016-01-06","Issuer"])
