"""Owner-private V1.3 study: nested open-limit 1%, 3%, >3% one-tick pullback.

Existing 44883-source close signal, structure and EMA5/10 unchanged.
Daily OHLC pullback is POTENTIAL LIMIT TOUCH, never a proven real fill.
"""
from __future__ import annotations
import argparse,csv,collections,hashlib,io,json,math,zipfile
from decimal import Decimal
from pathlib import Path
from research_backtest import v13_year1_dynamic_replay as old

ENTRY_POLICIES=("OPEN_LE1","OPEN_LE3","OPEN_LE3_OR_GT3_TICK_PULLBACK")
EMAS=(5,10)
STUDY_STATUS='EXPLORATORY_ONLY_UNVERIFIED_INTRADAY_TOUCH_CORPORATE_AND_HISTORIC_PIT'
FILL_FIELDS=['entry_policy','ema_period','entry_certainty','limit_price_one_tick_above_T_close','actual_original_Tplus1_open','actual_original_Tplus1_low','original_Tplus1_high','order_assumption','entry_selection_reason']
FIELDS=old.OUT_FIELDS+FILL_FIELDS


def next_stock_tick_price(price):
    """Ordinary TWSE/TPEx share price, not ETF tick ladder, point-in-time assumed.

    TWSE Operating Rules article 62, tick of the CURRENT trading price bracket.
    """
    p=Decimal(str(price))
    if not p.is_finite() or p<=0 or p.as_tuple().exponent < -4:
        raise ValueError('Positive finite ordinary stock tick price needed')
    if p<10: tick=Decimal('0.01')
    elif p<50: tick=Decimal('0.05')
    elif p<100: tick=Decimal('0.1')
    elif p<500: tick=Decimal('0.5')
    elif p<1000: tick=Decimal('1')
    else: tick=Decimal('5')
    # At a price-grid boundary, crossing uses the tick size at the current price.
    return float((p//tick+1)*tick)


def policy(ema):
    return {'name':f'STRUCT_R0_DAY3_0R_PREVK_EMA{ema}',
            'far_atr':2.5,'max_atr':4.,'breakeven_R':1.,
            'ema_trail':ema,'minimum_progress_R':0.,'observe_max':30}


def simulate_entry(bars,idx,ev,calendar,entry_policy,ema):
    if entry_policy not in ENTRY_POLICIES or ema not in EMAS:
        raise ValueError('Unsupported entry/EMA treatment')
    p=policy(ema)
    row={}  # computed by approved source simulator
    t=bars[idx]
    ref=float(t['close'])
    target=next_stock_tick_price(ref)
    has_next=idx+1<len(bars)
    d1=bars[idx+1] if has_next else None
    orig_open=float(d1['open']) if d1 and old.valid(d1) else None
    orig_low=float(d1['min']) if d1 and old.valid(d1) else None
    orig_high=float(d1['max']) if d1 and old.valid(d1) else None
    entry_class='NO_NEXT_SOURCE' if not has_next else 'BEFORE_POLICY_CHECK'
    certainty='NONE'
    if orig_open is not None:
        if orig_open<=ref*1.01+1e-8:
            entry_class='OPEN_LE1'
            certainty='OBSERVED_SOURCE_OPEN_ASSUME_FILL'
        elif orig_open<=ref*1.03+1e-8:
            entry_class='OPEN_GT1_LE3'
            certainty='OBSERVED_SOURCE_OPEN_ASSUME_FILL'
        else:
            if orig_low is not None and orig_low<=target+1e-8:
                entry_class='OPEN_GT3_LOWER_THAN_TICK_LIMIT'
                certainty='DAILY_LOW_TOUCH_ONLY_NOT_CONFIRMED_FILL'
            else:
                entry_class='OPEN_GT3_NO_TICK_TOUCH'
    target_eligible=(entry_class=='OPEN_LE1' or
       (entry_policy!='OPEN_LE1' and entry_class=='OPEN_GT1_LE3') or
       (entry_policy=='OPEN_LE3_OR_GT3_TICK_PULLBACK' and entry_class=='OPEN_GT3_LOWER_THAN_TICK_LIMIT'))
    if not target_eligible and orig_open is not None:
        row=old.result(ev,p,'NO_ENTRY','OPEN_ABOVE_POLICY_LIMIT_OR_NO_DAY_LOW_TOUCH')
    elif target_eligible and entry_class=='OPEN_LE1':
        row=old.simulate(bars,idx,ev,p,calendar)
    elif target_eligible and entry_class=='OPEN_GT1_LE3':
        row=simulate_core(bars,idx,ev,p,calendar)
    elif target_eligible and entry_class=='OPEN_GT3_LOWER_THAN_TICK_LIMIT':
        row=simulate_core(bars,idx,ev,p,calendar,target_entry_price=target)
    else:
        row=old.simulate(bars,idx,ev,p,calendar)
    row.update({'entry_policy':entry_policy,'ema_period':ema,
        'entry_certainty':row.get('entry_certainty',certainty if target_eligible else 'NONE'),
        'limit_price_one_tick_above_T_close':target,
        'actual_original_Tplus1_open':orig_open if orig_open is not None else '',
        'actual_original_Tplus1_low':orig_low if orig_low is not None else '',
        'original_Tplus1_high':orig_high if orig_high is not None else '',
        'order_assumption':'T+1 open if <= cap; else conditional limit at Tclose+1 ordinary tick, day low touch only',
        'entry_selection_reason':entry_class})
    return row


def simulate_core(bars,idx,ev,p,calendar_index,target_entry_price=None):
 T=bars[idx]
 evday=T['date']
 if idx+1>=len(bars):return old.result(ev,p,'RIGHT_CENSORED','NO_TPLUS1_SOURCE')
 d1=bars[idx+1]
 if calendar_index.get(d1['date'],-1)-calendar_index.get(evday,-100)!=1:
  return old.result(ev,p,'RIGHT_CENSORED','NO_NEXT_OFFICIAL_SOURCE_SESSION')
 if not old.valid(d1):return old.result(ev,p,'RIGHT_CENSORED','NO_VALID_NEXT_OPEN')
 entry=float(d1['open']) if target_entry_price is None else target_entry_price
 ref=float(T['close'])
 A=old.atr(bars,idx)
 if A is None or A<=0:return old.result(ev,p,'INVALID_STRUCTURE','NO_VALID_ASOF_ATR')
 anchor,typ=old.prior_structure(bars,idx,ev)
 if anchor is None or not 0<anchor<entry:
  return old.result(ev,p,'INVALID_STRUCTURE','NO_VALID_PRE_ENTRY_STRUCTURE')
 # Only for confirmed breakout, high old support may be replaced by signal T low.
 # T low is known by T+1 entry. It is not a fixed %-of-entry stop.
 prior_hi=max(float(b['max']) for b in bars[idx-20:idx])
 breakout=float(T['close'])>prior_hi
 if breakout and (entry-anchor)/A>p['far_atr']:
  prevk=float(T['min'])
  if 0<prevk<entry:
   anchor,typ=prevk,'BREAKOUT_SIGNAL_COMPLETED_K_LOW_FAR_ANCHOR'
  else:
   return old.result(ev,p,'INVALID_STRUCTURE','FAR_STRUCTURE_AND_PREVIOUS_K_NOT_VALID')
 risk=entry-anchor
 if risk<0.25*A or risk>p['max_atr']*A:
  return old.result(ev,p,'INVALID_STRUCTURE','STRUCTURE_TOO_CLOSE_OR_FAR_IN_ATR')
 # We did not verify all corporate actions; >25% gap is a conservative hard censor.
 stop=anchor
 opened=entry
 last_index=calendar_index[evday]
 minseen=entry;maxseen=entry
 highest_close=ref
 due_time=False
 held=0
 for j in range(idx+1,min(len(bars),idx+1+p['observe_max'])):
  b=bars[j]
  if not old.valid(b):
   r=old.result(ev,p,'RIGHT_CENSORED','BAD_SOURCE_BAR',d1['date'],entry,anchor,typ,held=held,trail=stop)
   r['initial_risk_atr']=round(risk/A,4);return r
  if calendar_index.get(b['date'],0)!=last_index+1:
   r=old.result(ev,p,'RIGHT_CENSORED','SOURCE_SESSION_GAP',d1['date'],entry,anchor,typ,held=held,trail=stop)
   r['initial_risk_atr']=round(risk/A,4);return r
  if j>idx+1:
   prevc=float(bars[j-1]['close'])
   if abs(float(b['open'])/prevc-1)>.25:
    r=old.result(ev,p,'RIGHT_CENSORED','POSSIBLE_CORPORATE_OR_PRICE_BREAK_GT25PCT',d1['date'],entry,anchor,typ,held=held,trail=stop)
    r['initial_risk_atr']=round(risk/A,4);return r
  last_index=calendar_index[b['date']]
  held+=1
  o,h,l,c=(float(b[k]) for k in ('open','max','min','close'))
  if j==idx+1 and target_entry_price is not None:
   o=target_entry_price
   h=max(entry,c)  # Day high may occur before limit entry; do not credit it
   l=min(l,entry,c)
  # Exit at OPEN if conditional time verdict confirmed previous EOD.
  # If open also gaps through effective stop, both orders execute at the
  # same open price; mark stop attribution for conservatism.
  if due_time:
   why='CONDITIONAL_DAY3_PROGRESS_TIME_NEXT_OPEN'
   if o<=stop:why='GAP_THROUGH_STOP_AT_TIME_EXIT_OPEN'
   r=old.result(ev,p,'EXIT_SIMULATED',why,d1['date'],entry,anchor,typ,b['date'],o,held,stop,
            (maxseen-entry)/risk,(minseen-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  if o<=stop:
   r=old.result(ev,p,'EXIT_SIMULATED','GAP_THROUGH_EFFECTIVE_STOP',d1['date'],entry,anchor,typ,b['date'],o,held,stop,
            (maxseen-entry)/risk,(minseen-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  if l<=stop:
   # The stop may have happened BEFORE this bar's high/low. Never credit
   # the day's high to an already-stopped trade (MFE lookahead).
   safe_favorable=max(maxseen,o)
   safe_adverse=min(minseen,stop)
   r=old.result(ev,p,'EXIT_SIMULATED','STRUCTURAL_STOP_TOUCHED_INTRADAY',d1['date'],entry,anchor,typ,b['date'],stop,held,stop,
            (safe_favorable-entry)/risk,(safe_adverse-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  minseen=min(minseen,l)
  maxseen=max(maxseen,h)
  # close-confirmed success => move structure for NEXT day only.
  progress=((c-entry)-old.COST*entry)/risk
  tomorrow=stop
  if c>highest_close and c>entry and c>float(T['max']):
   # Completed current day low is prior bar low for NEXT day.
   tomorrow=max(tomorrow,l)
  # At a realized EOD +1R (net) move defense to cost-adjusted breakeven.
  if progress>=p['breakeven_R']:
   tomorrow=max(tomorrow,entry*(1+old.COST))
  # EMA10/20 as moving protective stop candidates at EOD, not fixed-20 levels.
  if p['ema_trail'] and c>entry and j>=20:
   # Use at most 60 contiguous, recent completed valid bars, ensuring
   # EMA cannot be seeded from past emerging/previous-market source rows.
   begin=max(idx-59,j-59)
   recent=bars[begin:j+1]
   valid_recent=(len(recent)>=p['ema_trail'] and all(old.valid(x) for x in recent) and
                 all(calendar_index.get(recent[k]['date'],-1)==calendar_index.get(recent[k-1]['date'],-100)+1
                     for k in range(1,len(recent))))
   prices=[float(x['close']) for x in recent] if valid_recent else []
   def calc_ema(n):
    if len(prices)<n:return None
    x=sum(prices[:n])/n
    for val in prices[n:]:x=x+(2/(n+1))*(val-x)
    return x
   ema_val=calc_ema(p['ema_trail'])
   if ema_val is not None and ema_val<c:
    tomorrow=max(tomorrow,ema_val)
  # Closing through candidate tomorrow stop is not an intraday order;
  # preserve today's stop and allow higher stop only if below EOD close.
  if tomorrow<c:stop=tomorrow
  highest_close=max(highest_close,c)
  if held==3 and progress<=p['minimum_progress_R']:
   due_time=True
 if held>=p['observe_max']:
  reason='RIGHT_CENSORED_OBSERVATION_MAX_NO_FORCED_EXIT'
 else:reason='RIGHT_CENSORED_SOURCE_END_NO_FORCED_EXIT'
 r=old.result(ev,p,'RIGHT_CENSORED',reason,d1['date'],entry,anchor,typ,held=held,trail=stop,
          mfe=(maxseen-entry)/risk,mae=(minseen-entry)/risk)
 r['initial_risk_atr']=round(risk/A,4)
 return r



def run(root:Path,out:Path):
    """Incremental: re-use SHA-validated EMA5/EMA10 archived A outcomes;
    compute new B/C exits ONLY for stock-dates excluded by A. Source SHA
    recheck runs on EVERY original stock code before the extra simulations.
    """
    if out.exists(): raise FileExistsError('Use a fresh output folder')
    out.mkdir(parents=True)
    ema_path=root/'TW_V13_EMA5_vs_EMA10_Private_Replay_20261114.zip'
    expected='53a54fb483a48fc12b6350acf585c86391f2945d502ae5959468f273fabc17d6'
    if old.sha(ema_path)!=expected:raise ValueError('EMA5/EMA10 baseline private ZIP SHA mismatch')
    frozen=zipfile.ZipFile(ema_path)
    if frozen.testzip():raise ValueError('EMA private ZIP CRC invalid')
    baseline={}
    for line in csv.DictReader(io.StringIO(frozen.read('v13_dynamic_structural_all_events_PRIVATE.csv').decode('utf-8'))):
        ema=5 if line['policy'].endswith('EMA5') else 10 if line['policy'].endswith('EMA10') else None
        if ema not in EMAS:raise ValueError('Unexpected archived EMA policy')
        key=(line['code'],line['date'],ema)
        if key in baseline:raise ValueError('Duplicate EMA baseline keys')
        baseline[key]=line
    if len(baseline)!=2*44883:raise ValueError('Frozen EMA archive key count differs')
    sigzip=old.zsource(root/'TW_Year1_V13_First_Exploration_20261114_PRIVATE.zip')
    signals=list(csv.DictReader(io.StringIO(sigzip.read('all_exploratory_signal_events_PRIVATE.csv').decode('utf-8'))))
    if len(signals)!=44883:raise ValueError('Frozen first signal count changed')
    bycode=collections.defaultdict(list)
    for ev in signals:bycode[ev['code']].append(ev)
    calendar=old.source_calendar(root)
    rows=[];seen=set();matched=set()
    def decorate(x,ent,ema,reason,src_open,src_low,src_high,lim,cert):
        r=dict(x)
        r.update({'entry_policy':ent,'ema_period':ema,'entry_certainty':cert,
           'limit_price_one_tick_above_T_close':lim,
           'actual_original_Tplus1_open':src_open if src_open is not None else '',
           'actual_original_Tplus1_low':src_low if src_low is not None else '',
           'original_Tplus1_high':src_high if src_high is not None else '',
           'order_assumption':'T+1 original open if <= cap, else day-low conditional limit touch (no proven fill)',
           'entry_selection_reason':reason})
        return r
    for k,file in enumerate(list(old.PROVENANCE)[:5],1):
        archive=old.zsource(root/file)
        src_manifest=json.loads(archive.read('batch_manifest.json'))
        hashes={x['code']:x for x in src_manifest['observed']}
        for name in archive.namelist():
            if not name.startswith('raw/') or not name.endswith('.json'):continue
            code=name[4:-5]
            if code in seen:raise ValueError('Duplicate original source code')
            seen.add(code)
            raw=archive.read(name)
            if hashlib.sha256(raw).hexdigest()!=hashes[code]['raw_response_sha256']:
                raise ValueError('Original source member SHA mismatch')
            if code not in bycode:continue
            stock=json.loads(raw)['data'];stock.sort(key=lambda q:q['date'])
            index={q['date']:i for i,q in enumerate(stock)}
            if len(index)!=len(stock):raise ValueError('Duplicate stock date')
            for ev in bycode[code]:
                idx=index[ev['date']]
                T=stock[idx]
                if abs(float(T['close'])-float(ev['signal_T_close']))>1e-6:
                    raise ValueError('T-close mismatch')
                prev=float(T['close']);limit=next_stock_tick_price(prev)
                has_next=idx+1<len(stock)
                nextday=stock[idx+1] if has_next else None
                valid_next=nextday is not None and old.valid(nextday)
                contiguous=valid_next and calendar.get(nextday['date'],-1)==calendar.get(T['date'],-100)+1
                op=float(nextday['open']) if valid_next else None
                lo=float(nextday['min']) if valid_next else None
                hi=float(nextday['max']) if valid_next else None
                kind='INVALID_OR_MISSING_NEXT_SOURCE'
                if op is not None:
                    if op<=prev*1.01+1e-9:kind='OPEN_LE1'
                    elif op<=prev*1.03+1e-9:kind='OPEN_GT1_LE3'
                    elif lo<=limit+1e-9:kind='OPEN_GT3_TOUCH_TPLUS1_TICK_LIMIT'
                    else:kind='OPEN_GT3_NO_TICK_LIMIT_TOUCH'
                overrides={}
                if contiguous and kind=='OPEN_GT1_LE3':
                    for ema in EMAS:overrides[ema]=simulate_core(stock,idx,ev,policy(ema),calendar)
                hypotheticals={}
                if contiguous and kind=='OPEN_GT3_TOUCH_TPLUS1_TICK_LIMIT':
                    for ema in EMAS:
                        hypotheticals[ema]=simulate_core(stock,idx,ev,policy(ema),calendar,target_entry_price=limit)
                for ema in EMAS:
                    base=baseline[(code,ev['date'],ema)]
                    if kind=='OPEN_LE1':
                        # The original exact base A remains unchanged under B/C.
                        if base['scenario_state'] in ('NO_ENTRY',) and contiguous:
                            raise ValueError('Archived A unexpectedly no-entry for open<=1%')
                    for ent in ENTRY_POLICIES:
                        result=base
                        if ent!='OPEN_LE1' and ema in overrides:result=overrides[ema]
                        if ent=='OPEN_LE3_OR_GT3_TICK_PULLBACK' and ema in hypotheticals:result=hypotheticals[ema]
                        cert='NONE'
                        if result['scenario_state'] not in ('NO_ENTRY', 'RIGHT_CENSORED'):
                            cert=('DAILY_LOW_TOUCH_ONLY_NOT_CONFIRMED_FILL' if ent=='OPEN_LE3_OR_GT3_TICK_PULLBACK' and kind=='OPEN_GT3_TOUCH_TPLUS1_TICK_LIMIT'
                                  else 'OBSERVED_SOURCE_OPEN_ASSUME_FILL')
                        rows.append(decorate(result,ent,ema,kind,op,lo,hi,limit,cert))
            matched.add(code)
        print('SOURCE_ARCHIVE_CHECKPOINT',k,'verified_codes',len(seen),'source_scenarios',len(rows),flush=True)
    if matched!=set(bycode):raise ValueError('Not all original signal codes matched')
    if len(rows)!=len(signals)*len(ENTRY_POLICIES)*len(EMAS):raise ValueError('Wrong scenario count')
    # Preserve exact A source outcomes per immutable earlier private archive.
    for x in rows:
        if x['entry_policy']=='OPEN_LE1':
            prev=baseline[(x['code'],x['date'],x['ema_period'])]
            for field in old.OUT_FIELDS:
                if str(x.get(field,''))!=str(prev.get(field,'')):
                    raise ValueError(f'Original +1 baseline differs: {field}')
    rows.sort(key=lambda x:(x['entry_policy'],x['ema_period'],x['date'],x['code']))
    fn=out/'v13_entry_variants_and_ema5_ema10_PRIVATE.csv'
    with fn.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore');w.writeheader();w.writerows(rows)
    report_rows=[]
    for ent in ENTRY_POLICIES:
        for ema in EMAS:
            sub=[x for x in rows if x['entry_policy']==ent and x['ema_period']==ema]
            cnt=collections.Counter(x['scenario_state'] for x in sub)
            reasons=collections.Counter(x['entry_selection_reason'] for x in sub)
            exits=[x for x in sub if x['scenario_state']=='EXIT_SIMULATED']
            gains=[float(x['net_R']) for x in exits]
            days=[int(x['held_days']) for x in exits]
            touch=sum(x['entry_selection_reason']=='OPEN_GT3_TOUCH_TPLUS1_TICK_LIMIT' for x in exits)
            report_rows.append({'entry':ent,'ema':ema,'events':len(sub),
              'states':dict(cnt),'entry_classes':dict(reasons),
              'completed_exits':len(exits),'mean_R_conditional':round(sum(gains)/len(gains),6) if gains else None,
              'win_share_conditional':round(sum(g>0 for g in gains)/len(gains),5) if gains else None,
              'avg_held_days':round(sum(days)/len(days),3) if days else None,
              'completed_exits_potential_intraday_only':touch})
    report={'status':STUDY_STATUS,'source_date_period':old.PERIOD,
            'frozen_source_signals':len(signals),'scenario_count':len(rows),
            'source_original_sha':old.PROVENANCE,'EMA5_EMA10_archive_sha':expected,
            'official_tick_source':'https://twse-regulation.twse.com.tw/tw/law/DOC01_print.aspx?FLCODE=FL007304&FLNO=62',
            'intraday_conditional_limit_order_filled_in_real_book_verified':False,
            'no_tick_scope_mismatch_verified':False,
            'corporate_action_and_issuer_PIT_verified':False,
            'all_plus1_archived_source_results_exact_match':True,
            'rank_not_based_on_future_outcomes':True,'report':report_rows}
    (out/'v13_entry_policy_summary.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print('STUDY_DONE',json.dumps(report_rows,ensure_ascii=False),flush=True)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=Path('/mnt/data'))
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();run(a.root,a.out)