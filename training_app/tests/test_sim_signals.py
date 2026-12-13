"""模擬下單：讀取 13:35 推送名單（主程式快照＋老余）。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.signals import GROUPS, available_dates, load_groups, tags_for


def rec(code, name, section, metric):
    return {"stock_code": code, "stock_name": name, "section": section, "strategy": section, "sort_metric": metric}


class SignalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        (root / "snapshots").mkdir()
        (root / "laoyu_signals").mkdir()
        snap = {"date": "2026-12-11", "status": "confirmed", "records": [
            rec("2314", "台揚", "fvg", 2.5), rec("1519", "華城", "fvg", 2.0), rec("2316", "楠梓電", "fvg", 5.7),
            rec("6947", "台鎔科技", "crt_five", 8.28), rec("1519", "華城", "fvg", 1.0)]}
        (root / "snapshots" / "2026-12-11.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        draft = {"date": "2026-12-10", "status": "draft", "records": [rec("2330", "台積電", "fvg", 1)]}
        (root / "snapshots" / "2026-12-10.json").write_text(json.dumps(draft), encoding="utf-8")
        (root / "snapshots" / "2026-12-09.json").write_text("{broken", encoding="utf-8")
        lines = [{"_type": "run", "trade_date": "2026-12-11"},
                 {"stock_code": "1519", "stock_name": "華城", "pattern": "ict", "rr": 3.16},
                 {"stock_code": "2606", "stock_name": "裕民", "pattern": "std", "rr": 2.28}]
        (root / "laoyu_signals" / "laoyu_2026-12-11.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_group_order_follows_line(self):
        groups = load_groups(self.root, "2026-12-11")
        self.assertEqual([g["title"] for g in groups], ["低檔FVG回踩", "CRT五日下跌", "老余 標準破底翻", "老余 ICT破底翻"])

    def test_sorted_by_metric_and_deduplicated(self):
        fvg = load_groups(self.root, "2026-12-11")[0]["items"]
        self.assertEqual(fvg, [["2316", "楠梓電"], ["2314", "台揚"], ["1519", "華城"]])

    def test_tags_for_stock_in_two_groups(self):
        groups = load_groups(self.root, "2026-12-11")
        self.assertEqual(tags_for(groups, "1519"), ["低檔FVG回踩", "老余 ICT破底翻"])
        self.assertEqual(tags_for(groups, "9999"), [])

    def test_available_dates_skip_draft_and_broken(self):
        self.assertEqual(available_dates(self.root), ["2026-12-11"])

    def test_missing_day_is_empty(self):
        self.assertEqual(load_groups(self.root, "2026-12-01"), [])

    def test_groups_constant(self):
        self.assertEqual(GROUPS[0], ("main", "low_surge", "低檔爆量轉強"))
        self.assertEqual(GROUPS[-1], ("laoyu", "swap", "老余 互換"))
        self.assertEqual(len(GROUPS), 10)


if __name__ == "__main__":
    unittest.main()
