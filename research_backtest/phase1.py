"""Phase 1: auditable historical TW stock volume events; no trade backtest."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

API = 'https://api.finmindtrade.com/api/v4/data'
BAR_FIELDS = ('date', 'stock_id', 'open', 'high', 'low', 'close', 'volume_shares', 'turnover_twd')
EVENT_FIELDS = ('date', 'stock_id', 'open', 'close', 'volume_shares', 'vr1', 'vr5', 'vr60', 'matched', 'L1', 'L2', 'L3', 'L4', 'action_risk')


def fetch_finmind(dataset: str, stock_id: str, start: str, end: str, token: str = '') -> list[dict]:
    args = {'dataset': dataset, 'data_id': stock_id, 'start_date': start, 'end_date': end}
    if token:
        args['token'] = token
    url = API + '?' + urllib.parse.urlencode(args)
    for retry in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'TWVolumeResearch/phase1'})
            with urllib.request.urlopen(req, timeout=25) as response:
                payload = json.load(response)
            if str(payload.get('status')) != '200' or not isinstance(payload.get('data'), list):
                raise ValueError(f'FinMind {dataset} {stock_id}: status={payload.get("status")} msg={payload.get("msg")}')
            return payload['data']
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or retry == 2:
                raise RuntimeError(f'FinMind {dataset} {stock_id}: HTTP {exc.code}') from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if retry == 2:
                raise RuntimeError(f'FinMind {dataset} {stock_id}: network failure') from exc
        time.sleep(2**retry)
    raise RuntimeError('Retry exhausted')


def normalize_bars(records: list[dict], stock_id: str, examples: list | None = None) -> tuple[list[dict], Counter]:
    valid, failures, dates = [], Counter(), set()
    for row in records:
        try:
            day = str(row['date'])
            dt.date.fromisoformat(day)
            if day in dates:
                raise ValueError(f'duplicate date {stock_id} {day}')
            dates.add(day)
            nums = [float(row[k]) for k in ('open','max','min','close','Trading_Volume','Trading_money')]
            o,h,l,c,v,amount = nums
            if not all(map(math.isfinite, nums)):
                failures['nonfinite'] += 1
                continue
            if min(o,h,l,c) <= 0 or v < 0 or amount < 0 or h < max(o,c,l) or l > min(o,c,h):
                failures['invalid_ohlcv'] += 1
                if examples is not None and len(examples) < 10:
                    examples.append(dict(date=day, open=o, high=h, low=l, close=c, volume_shares=v))
                continue
            valid.append(dict(zip(BAR_FIELDS, (day,stock_id,o,h,l,c,int(v),amount))))
        except ValueError as exc:
            if 'duplicate date' in str(exc):
                raise
            failures['invalid_date_or_number'] += 1
        except (KeyError, TypeError, OverflowError):
            failures['missing_field'] += 1
    return sorted(valid, key=lambda row: row['date']), failures


def event_rows(bars: list[dict], min_history: int = 500, action_dates: set[str] | None = None, evaluate_from: str | None = None) -> list[dict]:
    """Only T close and prior data; action labels are retrospective QA, NOT trade signals."""
    volumes = [row['volume_shares'] for row in bars]
    action_indices = set() if action_dates is None else {i for i,b in enumerate(bars) if b['date'] in action_dates}
    result = []
    for i in range(max(min_history, 60), len(bars)):
        row = bars[i]
        if (evaluate_from is not None and row['date'] < evaluate_from) or row['close'] <= row['open']:
            continue
        prev = (volumes[i-1], sum(volumes[i-5:i])/5, sum(volumes[i-60:i])/60)
        ratios = [volumes[i]/x if x > 0 else None for x in prev]
        match = '+'.join(k for k,v in zip(('V1','V5','V60'),ratios) if v is not None and v >= 2)
        if not match:
            continue
        v_lots, avg5_lots = volumes[i]/1000, prev[1]/1000
        action_risk = 'unknown' if action_dates is None else ('near_action' if any(abs(i-j)<=3 for j in action_indices) else 'clear_in_list')
        result.append(dict(date=row['date'], stock_id=row['stock_id'], open=row['open'], close=row['close'],
                           volume_shares=volumes[i], vr1=ratios[0], vr5=ratios[1], vr60=ratios[2],
                           matched=match, L1=v_lots>=500, L2=v_lots>=1000, L3=avg5_lots>=300,
                           L4=v_lots>=500 and avg5_lots>=300, action_risk=action_risk))
    return result


def write_csv(file: Path, fields: tuple[str,...], rows: list[dict]) -> str:
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open('w', encoding='utf-8', newline='') as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return hashlib.sha256(file.read_bytes()).hexdigest()


def run(tickers: list[str], start: str, end: str, output: Path, min_history: int=500, token: str='', evaluate_from: str | None = None) -> dict:
    if not 1 <= len(tickers) <= 20 or len(set(tickers)) != len(tickers) or any(not re.fullmatch(r'[0-9]{4,6}', t) for t in tickers):
        raise ValueError('Small sample only: 1–20 unique numeric stock IDs, 4–6 digits')
    if dt.date.fromisoformat(start) > dt.date.fromisoformat(end):
        raise ValueError('start must be <= end')
    if evaluate_from and not (start <= evaluate_from <= end):
        raise ValueError('evaluate_from must be inside downloaded history range')
    if min_history < 60:
        raise ValueError('min_history must be >= 60')
    output.mkdir(parents=True, exist_ok=True)
    events, quality, hashes = [], [], {}
    for ticker in tickers:
        raw = fetch_finmind('TaiwanStockPrice', ticker, start, end, token)
        invalid_examples = []
        bars, invalid = normalize_bars(raw, ticker, invalid_examples)
        action_state = 'not_checked'
        action_dates = None
        if bars:
            try:
                actions = fetch_finmind('TaiwanStockDividendResult', ticker, start, end, token)
                action_dates = {str(row['date']) for row in actions if 'date' in row}
                action_state = 'available'
            except (ValueError, RuntimeError, KeyError) as exc:
                action_state = 'unavailable'
                print(f'[WARN] {ticker}: action QA unavailable: {exc}', file=sys.stderr)
        batch = event_rows(bars, min_history, action_dates, evaluate_from=evaluate_from)
        events.extend(batch)
        if bars:
            path = output / 'raw' / f'{ticker}.csv'
            hashes[str(path.relative_to(output))] = write_csv(path, BAR_FIELDS, bars)
        quality.append(dict(stock_id=ticker, source_rows=len(raw), valid_rows=len(bars), events=len(batch),
                            action_source=action_state, invalid=dict(invalid), invalid_examples=invalid_examples))
        print(f'[OK] {ticker}: valid bars={len(bars)}, events={len(batch)}, action QA={action_state}')
        time.sleep(1.5)
    if not any(item['valid_rows'] > min_history for item in quality):
        raise RuntimeError('No ticker has enough valid rows to evaluate any post-warm-up signal')
    events.sort(key=lambda e: (e['date'],e['stock_id']))
    hashes['events.csv'] = write_csv(output / 'events.csv', EVENT_FIELDS, events)
    manifest = dict(phase='phase1_event_inventory_only', source='FinMind/TaiwanStockPrice',
                    corporate_actions='FinMind/TaiwanStockDividendResult (QA flags ONLY)',
                    tickers=tickers, start=start, evaluate_from=evaluate_from, end=end, min_history=min_history,
                    raw_prices_not_adjusted=True, event_count=len(events), quality=quality, sha256=hashes,
                    warnings=['NO adjusted pattern labels, R, PnL or executable trade simulation',
                              'Corporate-action checks and historical delistings are incomplete',
                              'The sample is NOT a full-market 10–20 year backtest'])
    (output/'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True)+'\n', encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tickers', default='2330,2317,2603')
    parser.add_argument('--start', default='2020-01-01')
    parser.add_argument('--evaluate-from', default='2023-01-01')
    parser.add_argument('--end', default='2026-11-06')
    parser.add_argument('--out', default='research-output')
    parser.add_argument('--min-history', type=int, default=500)
    args = parser.parse_args()
    manifest = run([t.strip() for t in args.tickers.split(',')], args.start, args.end, Path(args.out),
                   args.min_history, os.getenv('FINMIND_API_TOKEN',''), args.evaluate_from)
    print(json.dumps({'events': manifest['event_count'], 'quality': manifest['quality']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
