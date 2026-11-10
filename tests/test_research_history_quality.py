import unittest
from research_backtest.history_quality import baseline, eligible, summarize


class HistoryQualityTest(unittest.TestCase):
    def test_unknown_and_future_membership_fail_closed(self):
        self.assertFalse(eligible({}, '2016-01-01'))
        r = dict(instrument_id='a', market='twse', security_type='common_stock',
                 listed_from='2010-01-01', known_at='2010-01-01', source='fixture',
                 delisted_from='2015-01-01')
        self.assertTrue(eligible(r, '2014-01-01'))
        self.assertFalse(eligible(r, '2015-01-01'))
        r['known_at'] = '2026-01-01'
        self.assertFalse(eligible(r, '2014-01-01'))

    def test_no_future_volume_in_denominator(self):
        bars = [dict(date=f'{i:04d}', volume_shares=100, open=1, close=2) for i in range(502)]
        bars[500]['volume_shares'] = 200
        result = baseline(bars, 500)
        self.assertEqual(result['ratios'], [2, 2, 2])
        bars[501]['volume_shares'] = 999999
        self.assertEqual(result, baseline(bars, 500))
        self.assertIsNone(baseline(bars, 499))

    def test_empty_and_auth_failure_are_not_coverage(self):
        self.assertEqual(summarize({'status': 200, 'data': []})['state'], 'empty_not_verified')
        self.assertEqual(summarize({'status': 402, 'data': []})['state'], 'unavailable')


if __name__ == '__main__':
    unittest.main()


def test_paid_tier_suspension_probe_is_not_requested(monkeypatch, tmp_path):
    """A public run never calls a Backer/Sponsor-only endpoint or invents no-halt."""
    import json
    from research_backtest import history_quality
    from research_backtest.history_auto_gate import evaluate

    urls = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"status": 200, "data": []}).encode("utf-8")

    def fake_urlopen(request, timeout):
        assert "TaiwanStockSuspended" not in request.full_url
        urls.append(request.full_url)
        return FakeResponse()

    monkeypatch.setattr(history_quality.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(history_quality.time, "sleep", lambda _: None)
    output_dir = tmp_path / "quality"
    report = history_quality.run(output_dir)

    restricted = [probe for probe in report["probes"]
                  if probe["state"] == "not_requested_paid_tier"]
    assert len(restricted) == 1
    entry = restricted[0]
    assert entry["request"]["dataset"] == "TaiwanStockSuspended"
    assert "data_id" not in entry["request"]
    assert entry["required_tier"] == "Backer/Sponsor"
    assert "file" not in entry and "sha256" not in entry
    assert report["actual_api_requests"] == len(urls)
    assert len(urls) == len(report["probes"]) - 1
    reviewed = evaluate(report, output_dir)
    assert reviewed["status"] == "STOP_REVIEW_REQUIRED"
    assert not reviewed["errors"]
    assert any("suspension" in message for message in reviewed["pending"])
