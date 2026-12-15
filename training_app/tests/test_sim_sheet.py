"""模擬下單：試算表欄位轉換、記憶體版 store、表頭遷移、Google Sheets 呼叫格式（不連網）。"""
from datetime import date
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.rules import Trade
from sim.sheet import (BASE_HEADER, HEADER, LIVE_NAME, OLD_HEADER, TEST_NAME, GoogleSheetStore, MemoryStore, drive_and_sheets,
                       ensure_header, open_store, row_to_trade, session_store, trade_to_row)

TODAY = "2026-12-12"
CASES = [
    Trade("2026-12-11", "1519", "華城", "低檔FVG回踩＋老余 ICT破底翻", "測試"),
    Trade("2026-12-10", "1795", "美時", "低檔爆量轉強", "", buy_price=121.0),
    Trade("2026-12-09", "2330", "台積電", "CRT五日下跌", "", buy_price=2160.0, sell_date="2026-12-14"),
    Trade("2026-11-03", "2371", "大同", "低檔FVG回踩", "a；b", buy_price=29.15, sell_date="2026-11-18",
          sell_price=25.25, ret=-13.38),
]


class CodecTests(unittest.TestCase):
    def test_round_trip_through_memory_store(self):
        store = MemoryStore([HEADER])
        for t in CASES:
            store.append_row(trade_to_row(t))
        rows = store.read_rows()
        for i, t in enumerate(CASES):
            got = row_to_trade(rows[i + 1], i + 2, TODAY)
            self.assertEqual(got, Trade(**{**t.__dict__, "row": i + 2}))

    def test_code_kept_as_text(self):
        self.assertEqual(trade_to_row(Trade("2026-12-11", "0050"))[1], "'0050")
        self.assertEqual(row_to_trade(["2026/12/11", "50"], 2, TODAY).code, "0050")
        self.assertEqual(row_to_trade(["2026/12/11", "'2330"], 2, TODAY).code, "2330")

    def test_pending_markers(self):
        row = trade_to_row(CASES[0])
        self.assertEqual(row[5], "待開盤")
        self.assertEqual(trade_to_row(CASES[2])[7], "待收盤")
        self.assertEqual(trade_to_row(CASES[3])[8], "-13.38%")
        self.assertEqual(trade_to_row(CASES[1])[0], "2026/12/10")

    def test_positive_return_is_not_a_formula(self):
        # 試算表把開頭是「+」的輸入當成公式：「+0.24%」會變成公式、顯示成 0.0024
        t = Trade("2026-12-13", "2330", "台積電", "自選", buy_price=2045.0, sell_date="2026-12-14", sell_price=2050.0, ret=0.24)
        self.assertEqual(trade_to_row(t)[8], "0.24%")

    def test_exported_formats(self):
        t = row_to_trade(["12/11/2026", "2330", "台積電", "x", "", "2,160", "2026/12/11", "2,010", "-6.94%"], 3, TODAY)
        self.assertEqual((t.click, t.buy_price, t.sell_date, t.sell_price, t.ret),
                         ("2026-12-11", 2160.0, "2026-12-11", 2010.0, -6.94))
        self.assertEqual(row_to_trade(["2026-12-11 0:00:00", "1519"], 2, TODAY).click, "2026-12-11")
        self.assertEqual(row_to_trade([" 2026/1/5 ", "1519"], 2, TODAY).click, "2026-01-05")

    def test_yearless_date_uses_today(self):
        self.assertEqual(row_to_trade(["12/11", "2330"], 2, TODAY).click, "2026-12-11")
        self.assertEqual(row_to_trade(["12/20", "2330"], 2, "2027-01-05").click, "2026-12-20")

    def test_unparsable_rows_skipped(self):
        self.assertIsNone(row_to_trade([], 2, TODAY))
        self.assertIsNone(row_to_trade(["", "", ""], 2, TODAY))
        self.assertIsNone(row_to_trade(["abc", "2330"], 2, TODAY))
        self.assertIsNone(row_to_trade(["2026/12/11", "台積電"], 2, TODAY))


class HandEditTests(unittest.TestCase):
    def test_bad_prices_are_ignored(self):
        for bad in ("0", "-5", "nan", "inf", "abc"):
            t = row_to_trade(["2026/12/09", "1795", "美時", "", "", bad], 2, TODAY)
            self.assertIsNone(t.buy_price, bad)

    def test_more_date_and_code_formats(self):
        self.assertEqual(row_to_trade(["2026.12.11", "2330 台積電"], 2, TODAY).key, ("2026-12-11", "2330"))
        self.assertEqual(row_to_trade(["2026年12月11日", "2330"], 2, TODAY).click, "2026-12-11")
        serial = str((date(2026, 12, 11) - date(1899, 12, 30)).days)
        self.assertEqual(row_to_trade([serial, "2330", "", "", "", "100", serial + ".0", "110"], 2, TODAY).sell_date,
                         "2026-12-11")

    def test_text_cells_cannot_become_formulas_or_dates(self):
        t = Trade("2026-12-11", "1519", "華城", "自選", "=SUM(A1)")
        row = trade_to_row(Trade("2026-12-11", "1519", "華城", "自選", "1/2"))
        self.assertEqual(row[2:5], ["'華城", "'自選", "'1/2"])
        self.assertEqual(row_to_trade(trade_to_row(t), 2, TODAY).note, "=SUM(A1)")

    def test_return_recomputed_from_prices(self):
        row = ["2026/12/09", "1795", "", "", "", "100", "2026/12/11", "110", "0.1"]
        self.assertEqual(row_to_trade(row, 2, TODAY).ret, 10.0)
        self.assertIsNone(row_to_trade(row[:6] + ["", "", "+5%"], 2, TODAY).ret)

    def test_unreadable_cells_lock_the_row(self):
        ok = row_to_trade(["2026/12/09", "1795", "", "", "", "待開盤", "", "", ""], 2, TODAY)
        self.assertFalse(ok.locked)
        for cells in (["119.5", "12月", "", ""], ["約120", "", "", ""], ["119.5", "", "129.5", ""],
                      ["119.5", "2026/12/11", "收盤", ""]):
            t = row_to_trade(["2026/12/09", "1795", "", "", ""] + cells, 2, TODAY)
            self.assertTrue(t.locked, cells)

    def test_update_range_touches_only_given_cells(self):
        s = MemoryStore([HEADER, ["12/9/2026", "1795", "美時", "x", "n", "待開盤", "", "", ""]])
        s.update_range(2, 5, ["121", "", "", ""])
        self.assertEqual(s.read_rows()[1], ["12/9/2026", "1795", "美時", "x", "n", "121", "", "", ""])


class IndustryColumnTests(unittest.TestCase):
    def test_row_has_industry_columns(self):
        t = Trade("2026-12-15", "2330", "台積電", "自選", industry="半導體業", chain="半導體：IC/晶圓製造")
        row = trade_to_row(t)
        self.assertEqual(len(HEADER), 13)
        self.assertEqual(HEADER[9:11], ["產業", "產業鏈"])
        self.assertEqual(row[9:11], ["'半導體業", "'半導體：IC/晶圓製造"])
        back = row_to_trade([c[1:] if c.startswith("'") else c for c in row], 2, "2026-12-15")
        self.assertEqual((back.industry, back.chain), ("半導體業", "半導體：IC/晶圓製造"))

    def test_formula_like_industry_is_text(self):
        self.assertEqual(trade_to_row(Trade("2026-12-15", "2330", industry="=x"))[9], "'=x")

    def test_nine_column_row_reads_blank_industry(self):
        t = row_to_trade(["2026/12/15", "2330", "台積電", "自選", "", "待開盤", "", "", ""], 2, "2026-12-15")
        self.assertEqual((t.industry, t.chain), ("", ""))

    def test_nine_column_header_is_extended(self):
        s = MemoryStore([list(BASE_HEADER), ["2026/12/15", "2330"]])
        ensure_header(s)
        self.assertEqual(s.read_rows()[0], HEADER)
        self.assertEqual(s.read_rows()[1], ["2026/12/15", "2330"])

    def test_custom_column_j_is_not_overwritten(self):
        s = MemoryStore([list(BASE_HEADER) + ["心得"]])
        with self.assertRaises(ValueError):
            ensure_header(s)
        self.assertEqual(s.read_rows()[0], list(BASE_HEADER) + ["心得"])


class StopColumnTests(unittest.TestCase):
    def test_header_has_stop_columns(self):
        self.assertEqual(HEADER[11:], ["停損價", "停損生效日"])

    def test_stop_round_trip(self):
        row = trade_to_row(Trade("2026-12-14", "2330", "台積電", stop=100.5, stop_from="2026-12-16"))
        self.assertEqual(row[11:], ["100.5", "2026/12/16"])
        back = row_to_trade(row, 2, "2026-12-16")
        self.assertEqual((back.stop, back.stop_from, back.locked), (100.5, "2026-12-16", False))

    def test_unreadable_stop_cells_lock_the_row(self):
        base = trade_to_row(Trade("2026-12-14", "2330", "台積電"))[:11]
        self.assertTrue(row_to_trade(base + ["abc", ""], 2, "2026-12-16").locked)
        self.assertTrue(row_to_trade(base + ["100", "下週"], 2, "2026-12-16").locked)

    def test_manual_stop_without_date_is_read(self):
        base = trade_to_row(Trade("2026-12-14", "2330", "台積電"))[:11]
        t = row_to_trade(base + ["100", ""], 2, "2026-12-16")
        self.assertEqual((t.stop, t.stop_from, t.locked), (100.0, None, False))

    def test_eleven_column_header_gets_l_and_m_only(self):
        data = ["2026/12/14", "6697", "東捷資訊", "x", "", "58.4", "", "", "", "資訊服務業", "人工智慧"]
        s = MemoryStore([HEADER[:11], data])
        ensure_header(s)
        self.assertEqual(s.read_rows(), [HEADER, data])

    def test_nine_column_header_gets_j_to_m(self):
        s = MemoryStore([list(BASE_HEADER)])
        ensure_header(s)
        self.assertEqual(s.read_rows()[0], HEADER)

    def test_custom_column_l_is_not_overwritten(self):
        head = HEADER[:11] + ["心得"]
        s = MemoryStore([head])
        with self.assertRaises(ValueError):
            ensure_header(s)
        self.assertEqual(s.read_rows()[0], head)


class SessionStoreTests(unittest.TestCase):
    def test_tab_open_before_deploy_gets_new_store_and_extended_header(self):
        # 部署前就開著的分頁：session 裡是舊程式的連線物件（舊 key），試算表還是 9 欄
        sheet = MemoryStore([list(BASE_HEADER), ["2026/12/15", "2330"]])
        state = {"sim_store": object(), "sim_store_key": ("sid", "live")}
        self.assertIs(session_store(state, ("sid", "live"), lambda: sheet), sheet)
        self.assertEqual(sheet.read_rows()[0], HEADER)

    def test_same_tab_reuses_store(self):
        made = []

        def make():
            made.append(1)
            return MemoryStore([HEADER])
        state = {}
        a = session_store(state, ("sid", "live"), make)
        self.assertIs(session_store(state, ("sid", "live"), make), a)
        self.assertEqual(len(made), 1)

    def test_custom_header_raises_and_is_checked_again_next_time(self):
        state = {}
        with self.assertRaises(ValueError):
            session_store(state, ("sid", "live"), lambda: MemoryStore([list(BASE_HEADER) + ["心得"]]))
        self.assertNotIn("sim_store", state)


class HeaderTests(unittest.TestCase):
    def test_empty_sheet_gets_header(self):
        s = MemoryStore([])
        ensure_header(s)
        self.assertEqual(s.read_rows(), [HEADER])

    def test_old_header_migrates_without_shifting_data(self):
        s = MemoryStore([list(OLD_HEADER), ["2026/12/01", "2330", "突破", "備註"]])
        ensure_header(s)
        rows = s.read_rows()
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(rows[1][:5], ["2026/12/01", "2330", "", "突破", "備註"])

    def test_unknown_header_raises(self):
        with self.assertRaises(ValueError):
            ensure_header(MemoryStore([["代碼", "日期"]]))

    def test_current_header_untouched(self):
        s = MemoryStore([list(HEADER), ["2026/12/01", "2330"]])
        ensure_header(s)
        self.assertEqual(s.read_rows()[1][:2], ["2026/12/01", "2330"])


class Call:
    def __init__(self, log, name, result):
        self.log, self.name, self.result = log, name, result

    def __call__(self, **kw):
        self.log.append((self.name, kw))
        return self

    def execute(self):
        return self.result


class FakeSheets:
    def __init__(self, values=None):
        self.log, self.values_ = [], values if values is not None else [list(HEADER)]

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def get(self, **kw):
        if "range" in kw:
            return Call(self.log, "values.get", {"values": self.values_})(**kw)
        return Call(self.log, "get", {"sheets": [{"properties": {"sheetId": 77, "title": "我的觀察清單"}}]})(**kw)

    def __getattr__(self, name):  # append / update / batchUpdate
        return Call(self.log, name, {})


class GoogleStoreTests(unittest.TestCase):
    def test_delete_row_uses_zero_based_range(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").delete_row(7)
        name, kw = fs.log[-1]
        self.assertEqual(name, "batchUpdate")
        rng = kw["body"]["requests"][0]["deleteDimension"]["range"]
        self.assertEqual((rng["sheetId"], rng["dimension"], rng["startIndex"], rng["endIndex"]), (77, "ROWS", 6, 7))

    def test_append_uses_user_entered_and_quoted_tab(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").append_row(["a"])
        name, kw = fs.log[-1]
        self.assertEqual((name, kw["valueInputOption"], kw["range"]), ("append", "USER_ENTERED", "'我的觀察清單'!A1"))

    def test_update_row_range(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").update_row(5, ["x"] * 9)
        name, kw = fs.log[-1]
        self.assertEqual((name, kw["range"]), ("update", "'我的觀察清單'!A5:I5"))

    def test_read_rows_stringifies(self):
        fs = FakeSheets([list(HEADER), ["2026/12/11", 1519]])
        self.assertEqual(GoogleSheetStore(fs, "SID").read_rows()[1], ["2026/12/11", "1519"])

    def test_read_rows_ignores_display_format(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").read_rows()
        kw = [kw for name, kw in fs.log if name == "values.get"][0]
        self.assertEqual((kw["valueRenderOption"], kw["dateTimeRenderOption"]), ("UNFORMATTED_VALUE", "SERIAL_NUMBER"))

    def test_read_rows_covers_industry_columns(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").read_rows()
        kw = [kw for name, kw in fs.log if name == "values.get"][0]
        self.assertEqual(kw["range"], "'我的觀察清單'!A1:M")   # 讀到 J–M（產業、產業鏈、停損價、停損生效日）

    def test_update_range_a1(self):
        fs = FakeSheets()
        GoogleSheetStore(fs, "SID").update_range(5, 4, ["a", "b", "c", "d", "e"])
        name, kw = fs.log[-1]
        self.assertEqual((name, kw["range"], kw["valueInputOption"]), ("update", "'我的觀察清單'!E5:I5", "USER_ENTERED"))


class FakeFiles:
    def __init__(self, items):
        self.items, self.n = items, 0

    def files(self):
        return self

    def list(self, q, fields=None):
        parent = re.search(r"'([^']+)' in parents", q)[1]
        name = re.search(r"name = '([^']+)'", q)[1]
        mime = re.search(r"mimeType = '([^']+)'", q)
        got = [f for f in self.items if parent in f["parents"] and f["name"] == name
               and (not mime or f["mimeType"] == mime[1])]
        return Call([], "list", {"files": got})

    def create(self, body, media_body=None, fields=None):
        self.n += 1
        f = {"id": f"new{self.n}", "webViewLink": f"https://x/new{self.n}", **body}
        self.items.append(f)
        return Call([], "create", f)


FOLDER = "application/vnd.google-apps.folder"
SHEET = "application/vnd.google-apps.spreadsheet"


class OpenStoreTests(unittest.TestCase):
    def test_test_sheet_created_when_missing(self):
        drive = FakeFiles([{"id": "sub", "name": "V2_影子掃描", "mimeType": FOLDER, "parents": ["ROOT"]}])
        store, link = open_store(drive, FakeSheets(), "ROOT", "test", media=lambda data, mime: data)
        created = [f for f in drive.items if f["name"] == TEST_NAME]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["parents"], ["sub"])
        self.assertTrue(link.startswith("https://x/"))
        self.assertIsInstance(store, GoogleSheetStore)

    def test_live_sheet_reused_and_missing_without_create(self):
        drive = FakeFiles([{"id": "sub", "name": "V2_影子掃描", "mimeType": FOLDER, "parents": ["ROOT"]},
                           {"id": "W", "name": LIVE_NAME, "mimeType": SHEET, "parents": ["sub"], "webViewLink": "L"}])
        store, link = open_store(drive, FakeSheets(), "ROOT", "live")
        self.assertEqual((store.id, link), ("W", "L"))
        self.assertIsNone(open_store(drive, FakeSheets(), "ROOT", "test", create=False))

    def test_check_header_false_leaves_old_header(self):
        drive = FakeFiles([{"id": "sub", "name": "V2_影子掃描", "mimeType": FOLDER, "parents": ["ROOT"]},
                           {"id": "W", "name": LIVE_NAME, "mimeType": SHEET, "parents": ["sub"], "webViewLink": "L"}])
        fs = FakeSheets([list(OLD_HEADER)])
        store, _ = open_store(drive, fs, "ROOT", "live", create=False, check_header=False)
        self.assertEqual(store.id, "W")
        self.assertFalse([c for c in fs.log if c[0] in ("update", "batchUpdate")])

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            open_store(FakeFiles([]), FakeSheets(), "ROOT", "prod")


class ServiceTests(unittest.TestCase):
    def test_drive_and_sheets_build_offline(self):
        drive, sheets = drive_and_sheets("cid", "secret", "refresh")
        self.assertTrue(hasattr(drive, "files"))
        self.assertTrue(hasattr(sheets, "spreadsheets"))


if __name__ == "__main__":
    unittest.main()
