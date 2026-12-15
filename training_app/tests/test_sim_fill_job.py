"""模擬下單：15:40 影子掃描補價格（假的試算表與 K 線，不連網）。"""
from datetime import datetime
import io
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sim.fill_job as J
from sim.rules import TPE, Trade
from sim.sheet import BASE_HEADER, HEADER, OLD_HEADER, MemoryStore, trade_to_row

BARS = {"d": ["2026-12-10", "2026-12-11"], "o": [119.5, 121.0], "h": [126.0, 130.0], "l": [119.0, 120.5],
        "c": [125.0, 129.5], "v": [2, 3]}
NOW = datetime(2026, 12, 11, 15, 40, tzinfo=TPE)


INFO = ({"1795": "美時"}, {"1795": "生技醫療業"})
CHAINS = {"1795": "製藥：中、西藥製劑"}


def run(stores):
    calls = []

    def fake_open(drive, sheets, folder, mode, create=True, check_header=True):
        calls.append((folder, mode, create, check_header))
        got = stores[mode]
        if isinstance(got, Exception):
            raise got
        return None if got is None else (got, "link")
    out = io.StringIO()
    with mock.patch.object(J, "open_store", fake_open), mock.patch.object(J, "fetch_holidays", lambda y: set()), \
            redirect_stdout(out):
        code = J.main(["--parent", "X"], services=(object(), object()), get_bars=lambda c: BARS, now=NOW,
                      info=INFO, chain_map=CHAINS)
    return code, out.getvalue(), calls


class FillJobTests(unittest.TestCase):
    def test_fills_test_sheet_even_if_live_fails(self):
        test = MemoryStore([HEADER, trade_to_row(Trade("2026-12-10", "1795", "美時"))])
        code, out, calls = run({"test": test, "live": PermissionError("403")})
        self.assertEqual(code, 0)
        self.assertEqual(test.read_rows()[1][5], "121")
        self.assertIn("模擬下單_測試：補 1 筆", out)
        self.assertIn("我的觀察清單：失敗", out)
        self.assertEqual({(m, cr, ch) for _, m, cr, ch in calls}, {("test", False, False), ("live", False, False)})

    def test_skips_missing_and_unmigrated_sheets(self):
        live = MemoryStore([list(OLD_HEADER), ["2026/12/01", "2330", "突破", ""]])
        code, out, _ = run({"test": None, "live": live})
        self.assertEqual(code, 0)
        self.assertEqual(live.read_rows()[0], OLD_HEADER)
        self.assertIn("模擬下單_測試：不存在，跳過", out)
        self.assertIn("我的觀察清單：還不是模擬下單格式，跳過", out)

    def test_extends_nine_column_header_and_fills_industry(self):
        nine = trade_to_row(Trade("2026-12-10", "1795", "美時"))[:9]
        live = MemoryStore([list(BASE_HEADER), nine])
        code, out, _ = run({"test": None, "live": live})
        rows = live.read_rows()
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(rows[1][5], "121")
        self.assertEqual(rows[1][9:11], ["'生技醫療業", "'製藥：中、西藥製劑"])
        self.assertIn("我的觀察清單：補 1 筆價格、1 筆產業", out)

    def test_stop_exit_happens_in_job(self):
        held = Trade("2026-12-09", "1795", "美時", buy_price=119.5, stop=120.8, stop_from="2026-12-11")
        live = MemoryStore([HEADER, trade_to_row(held)])
        code, out, _ = run({"test": None, "live": live})
        row = live.read_rows()[1]
        self.assertEqual(row[6:8], ["2026/12/11", "120.8"])
        self.assertIn("停損 120.8 觸發", row[4])
        self.assertIn("我的觀察清單：補 1 筆價格", out)

    def test_manual_stop_gets_effective_date(self):
        held = trade_to_row(Trade("2026-12-09", "1795", "美時", buy_price=119.5))[:11] + ["100", ""]
        live = MemoryStore([HEADER, held])
        run({"test": None, "live": live})
        self.assertEqual(live.read_rows()[1][11:], ["100", "2026/12/14"])

    def test_custom_column_j_is_left_alone(self):
        live = MemoryStore([list(BASE_HEADER) + ["心得"], trade_to_row(Trade("2026-12-10", "1795", "美時"))[:9]])
        code, out, _ = run({"test": None, "live": live})
        self.assertEqual(live.read_rows()[0], list(BASE_HEADER) + ["心得"])
        self.assertIn("我的觀察清單：失敗", out)

    def test_without_credentials_skips(self):
        out = io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), redirect_stdout(out):
            self.assertEqual(J.main(["--parent", "X"]), 0)
        self.assertIn("跳過", out.getvalue())


if __name__ == "__main__":
    unittest.main()
