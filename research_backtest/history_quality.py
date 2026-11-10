"""Bounded provider reconnaissance. Never promotes samples to a PIT universe."""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from research_backtest.phase1 import normalize_bars

API = 'https://api.finmindtrade.com/api/v4/data'
# Provider docs (2026-11-10): TaiwanStockSuspended is Backer/Sponsor-only.
# Do not attempt it using the public, unauthenticated research probe.
RESTRICTED_DATASETS = {
    'TaiwanStockSuspended': {
        'required_tier': 'Backer/Sponsor',
        'source_url': 'https://finmind.github.io/tutor/TaiwanMarket/Technical/',
        'reason': 'Paid-tier data unavailable to public probe; suspension coverage unverified',
    }
}



def summarize(payload):
    if str(payload.get('status')) != '200' or not isinstance(payload.get('data'), list):
        return {'state': 'unavailable', 'provider_status': payload.get('status')}
    rows = payload['data']
    dates = sorted(str(r['date']) for r in rows if r.get('date'))
    return {'state': 'observed' if rows else 'empty_not_verified', 'rows': len(rows),
            'first_date': dates[0] if dates else None, 'last_date': dates[-1] if dates else None,
            'columns': sorted({k for r in rows for k in r})}


def eligible(row, asof):
    """Unknown identity, validity or knowledge time fails closed."""
    required = ('instrument_id', 'market', 'security_type', 'listed_from', 'known_at', 'source')
    if any(not row.get(k) for k in required):
        return False
    return (row['market'] in ('twse', 'tpex') and row['security_type'] == 'common_stock'
            and row['known_at'] <= asof and row['listed_from'] <= asof
            and (not row.get('delisted_from') or asof < row['delisted_from']))


def baseline(bars, event_index, min_history=500):
    """Volume denominators contain only prior valid bars; T is confirmation only."""
    if min_history < 60 or event_index < min_history or event_index >= len(bars):
        return None
    prior = bars[:event_index]
    if any(a['date'] >= b['date'] for a, b in zip(bars, bars[1:])):
        raise ValueError('Dates must be unique and increasing')
    denominators = [prior[-1]['volume_shares'],
                    sum(b['volume_shares'] for b in prior[-5:])/5,
                    sum(b['volume_shares'] for b in prior[-60:])/60]
    current = bars[event_index]
    ratios = [current['volume_shares']/v if v > 0 else None for v in denominators]
    return {'features_asof': prior[-1]['date'], 'confirmed_at': current['date'],
            'ratios': ratios, 'base_volume_event': current['close'] > current['open']
            and any(v is not None and v >= 2 for v in ratios)}


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    probes = [('TaiwanStockInfo', None, '2006-01-01', '2026-11-06'),
              ('TaiwanStockDelisting', None, '2006-01-01', '2026-11-06'),
              ('TaiwanStockTradingDate', None, '2006-01-01', '2026-11-06')]
    # Fixed calendar boundary probes and both exchanges; delisted members selected
    # only from the returned provider inventory, not guessed from today's universe.
    for ticker in ('2330', '6488'):
        for year in (2006, 2016, 2025):
            probes.append(('TaiwanStockPrice', ticker, f'{year}-01-01', f'{year}-01-31'))
    for dataset in ('TaiwanStockDividendResult', 'TaiwanStockCapitalReductionReferencePrice',
                    'TaiwanStockSuspended'):
        probes.append((dataset, '2603', '2022-01-01', '2022-12-31'))
    results = []
    i = 0
    while i < len(probes):
        dataset, ticker, start, end = probes[i]
        params = dict(dataset=dataset, start_date=start, end_date=end)
        # Suspension dataset docs specify a market-wide date query, not data_id.
        if ticker and dataset not in RESTRICTED_DATASETS:
            params['data_id'] = ticker
        name = f'{i:02d}_{dataset}_{ticker or "inventory"}.json'
        fetched = dt.datetime.now(dt.timezone.utc).isoformat()
        if dataset in RESTRICTED_DATASETS:
            # Policy skip, not an empty dataset or proof of no suspensions.
            results.append(dict(request=params, checked_at=fetched,
                                state='not_requested_paid_tier', **RESTRICTED_DATASETS[dataset]))
            i += 1
            continue
        try:
            request = urllib.request.Request(API+'?'+urllib.parse.urlencode(params),
                                             headers={'User-Agent': 'TWVolumeResearch/quality-gate'})
            with urllib.request.urlopen(request, timeout=25) as response:
                raw = response.read()
            payload = json.loads(raw)
            summary = summarize(payload)
            (out/name).write_bytes(raw)
            summary.update(file=name, sha256=hashlib.sha256(raw).hexdigest())
            if dataset == 'TaiwanStockDelisting' and summary['state'] == 'observed':
                candidates = sorted({str(r.get('stock_id', '')) for r in payload['data']
                                     if str(r.get('stock_id', '')).isdigit()
                                     and len(str(r.get('stock_id', ''))) == 4
                                     and not str(r.get('stock_id', '')).startswith('0')})[:2]
                for code in candidates:
                    probes.append(('TaiwanStockPrice', code, '2006-01-01', '2026-11-06'))
        except Exception as exc:
            # No credentials used; do not serialize arbitrary exception/URL strings.
            summary = {'state': 'request_failed', 'error_type': type(exc).__name__}
            if hasattr(exc, 'code'):
                summary['http_status'] = exc.code
        results.append(dict(request=params, retrieved_at=fetched, **summary))
        i += 1
        time.sleep(1)
    calendar = set()
    for result in results:
        if result['request']['dataset'] == 'TaiwanStockTradingDate' and result['state'] == 'observed':
            calendar = {r['date'] for r in json.loads((out/result['file']).read_bytes())['data']}
    for result in results:
        if result['request']['dataset'] == 'TaiwanStockPrice' and result['state'] == 'observed':
            bars, failures = normalize_bars(json.loads((out/result['file']).read_bytes())['data'],
                                           result['request']['data_id'])
            dates = {b['date'] for b in bars}
            expected = {d for d in calendar if result['request']['start_date'] <= d <= result['request']['end_date']}
            result['bar_qa'] = {'valid_bars': len(bars), 'invalid': dict(failures),
                                'outside_provider_calendar': sorted(dates-calendar),
                                'missing_vs_requested_calendar': len(expected-dates),
                                'missing_interpretation': 'unclassified: listing dates and suspensions required'}
    report = {'schema_version': 1, 'scope': 'bounded_provider_probe_not_market_coverage',
              'probes': results, 'coverage_denominator': None,
              'actual_api_requests': sum(r['state'] != 'not_requested_paid_tier' for r in results),
              'gates': {k: 'NOT_VERIFIED' for k in ('historical_universe', 'official_calendar',
                        'corporate_actions', 'point_in_time_availability', 'license', 'cross_vendor')},
              'pattern_labels_enabled': False, 'trade_simulation_enabled': False,
              'constraints': {'long_only': True, 'max_positions': 5, 'max_weight': 0.2,
                              'line_one_stock_per_line': True},
              'warnings': ['Current master is not historical membership',
                           'First/last returned dates do not prove continuous coverage',
                           'Provider date is not known_at; no inferred historical publication time',
                           'Empty/unavailable event responses do not mean no corporate actions',
                           'Paid-tier suspended-trading data was NOT queried and remains unverified']}
    (out/'quality_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.out), ensure_ascii=False))
