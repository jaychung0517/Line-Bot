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
