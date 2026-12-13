import unittest
from pathlib import Path
from unittest.mock import patch

from research_backtest import v13_historical_collection_gate as gate


class HistoricalCollectionGateTests(unittest.TestCase):
    def setUp(self):
        self.days = [*gate.earlier_index.PILOT_DATES, "2016-01-05"]
        self.stock = {
            "requested_start": gate.stock2016.START,
            "requested_end": gate.stock2016.END,
            "completed": {},
        }
        self.market = {
            "pilot_verified": False,
            "not_official_spot_historical_full_certification": True,
            "completed": {},
            "review_required": {},
        }
        for target, value in (
            ("stock.seeds", (["2330", "2317"], {})),
            ("stock.restore_state", self.stock),
            ("index.calendar_from_verified_zip", self.days),
            ("index.prior_state", self.market),
        ):
            replacement = patch(f"{gate.__name__}.{target}", return_value=value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def check(self):
        return gate.plan(Path("stock.zip"), Path("info.zip"), Path("other.zip"), Path("index.zip"))

    def test_incomplete_lanes_have_independent_counts(self):
        self.stock["completed"]["2330"] = {"state": "ORIGINAL_SOURCE_REPLAYED"}
        result = self.check()
        self.assertEqual(result["stock_remaining_unrequested"], 1)
        self.assertEqual(result["index_remaining_unrequested"], 7)
        self.assertFalse(result["formal_backtest_allowed"])

    def test_exhausted_candidates_include_review_rows_with_no_formal_admission(self):
        self.stock["completed"] = {
            "2330": {"state": "ORIGINAL_SOURCE_REPLAYED"},
            "2317": {"state": "SOURCE_REVIEW_REQUIRED"},
        }
        self.market["pilot_verified"] = True
        self.market["completed"] = {
            day: {"original_raw_sha256": "a" * 64, "source_archive_run_id": "123"}
            for day in gate.earlier_index.PILOT_DATES
        }
        self.market["review_required"]["2016-01-05"] = {
            "raw_sha256": "b" * 64, "source_archive_run_id": "123",
        }
        result = self.check()
        self.assertEqual(result["stock_remaining_unrequested"], 0)
        self.assertEqual(result["index_remaining_unrequested"], 0)
        self.assertEqual(result["stock_source_review_required"], 1)
        self.assertEqual(result["index_source_review_required"], 1)
        self.assertFalse(result["formal_backtest_allowed"])

    def test_failed_pilot_requires_review_with_unrequested_dates(self):
        self.market["review_required"][self.days[0]] = {
            "raw_sha256": "a" * 64, "source_archive_run_id": "123",
        }
        result = self.check()
        self.assertTrue(result["index_pilot_blocked"])
        self.assertEqual(result["index_remaining_unrequested"], 6)

    def test_invalid_index_provenance_fails_closed(self):
        self.market["completed"]["2016-01-05"] = {"original_raw_sha256": "incorrect"}
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.check()


def test_550_request_budget_reassigns_index_share_after_checkpoint():
    assert gate.source_batch_caps(True, True, 335) == (413, 137)
    assert gate.source_batch_caps(True, True, 61) == (413, 61)
    assert gate.source_batch_caps(True, False, 0) == (550, 0)
    assert gate.source_batch_caps(False, True, 250) == (0, 137)
    assert gate.source_batch_caps(False, False, 0) == (0, 0)
