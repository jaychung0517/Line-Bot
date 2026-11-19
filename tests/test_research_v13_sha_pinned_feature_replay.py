import hashlib
import json
from datetime import date, timedelta

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research_backtest.v13_sha_pinned_feature_replay import replay


def write_pinned(path, value):
    data = json.dumps(value).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class VerifiedReplayTests(unittest.TestCase):
    def test_verified_replay_preserves_unknowns_and_does_not_read_t_price(self):
        with TemporaryDirectory() as directory:
            self.check_replay(Path(directory))

    def check_replay(self, tmp_path):
        days = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(121)]
        bars = [
            {"date": day, "stock_id": "2330", "open": 10, "max": 11, "min": 9,
             "close": 10, "Trading_Volume": 100, "Trading_money": 1000}
            for day in days[:-1]
        ]
        source = tmp_path / "2330.json"
        raw_sha = write_pinned(source, {"status": 200, "data": bars})
        study = tmp_path / "study.json"
        study_sha = write_pinned(study, {
            "sessions": days, "events": [["2330", days[-1]], ["2317", days[-1]]],
            "stock_sha256": {"2330": raw_sha},
        })
        result = replay(study, study_sha, tmp_path)
        assert result["formal_research_accepted"] is False
        assert result["states"] == {
            "UNKNOWN_NO_PINNED_SOURCE": 1, "VALID_TMINUS1_EXPLORATORY": 1,
        }
        assert result["events"][1]["asof_date"] == days[-2]
        assert result["feature_counts"]["pre_nr4"] == {"true": 0, "false": 1, "unknown": 1}
        assert result["feature_counts"]["pre_relative_strength20_gt_taiex"]["unknown"] == 2

        source.write_bytes(source.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            replay(study, study_sha, tmp_path)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            replay(study, "0" * 64, tmp_path)
