"""V1.3 offline dynamic-structure R exploratory replay, full 44,883 original events.

Read only user-private original SHA-pinned FinMind archives. Never generate original
market prices on GitHub. Period study 2025-11-13..2026-11-13, as-of 2026 survivors.
No future features for T entry. No fixed-% stop, no forced three-day exit.
Original corporate-action cash/share ledger and true tradability NOT verified.
"""
from __future__ import annotations
import argparse,collections,csv,hashlib,io,json,math,statistics,zipfile,sys
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass

PROVENANCE={
 'finmind-free-year1-raw-43440452615.zip':'c051c9e47db2141777ff0dc5ad23dd9d88c93df3ecf511ddb6718be925c6534b',
 'finmind-free-year1-raw-43505931675.zip':'bd0e84333193746bbacfae9999f0d705d84100b150b8ffc30c1a8ea78f187c14',
 'finmind-free-year1-raw-43531436348.zip':'7d3079b6addb6d3fb4b7503ad4f33d049cfe64d40f2c2235bda89c71e0e9eb29',
 'finmind-free-year1-raw-43541429834.zip':'3a95c26099bb3ca328a48e1b443c58f0b62e0f0e9a8d4ea8f29ae6f36d90b170',
 'finmind-free-year1-raw-43552416647.zip':'efb1d2c796491dc9ed3e7189a8a591a136377eb372bd95201506100cfaf3b7c4',
 'TW_Year1_V13_First_Exploration_20261114_PRIVATE.zip':'07429452d7f6d93a4119faa47379ca072981d77c7359cb5b424e2455e406bdae',
 'P0_FinMind_Free_Six_Source_20261113.zip':'7bb132dcf98d67f984b738304d2c3734c84e4eb4a68fa4fafa7e43989409e335',
}
PERIOD=('2025-11-13','2026-11-13')
COST=0.0038
BINS=((2,2.5,'2-2.5'),(2.5,3,'2.5-3'),(3,4,'3-4'),(4,5,'4-5'),(5,6,'5-6'),(6,8,'6-8'),(8,10,'8-10'),(10,float('inf'),'10+'))
OUT_FIELDS=['code','date','venue_current_2026','signal_close','signal_multipler','volume_bucket','source_event_condition','pre_flags','policy','scenario_state','reason','structure_anchor','initial_stop','initial_risk_pct','initial_risk_atr','entry_date','entry_price','exit_date','exit_price','held_days','gross_R','net_R','stop_to_tomorrow','max_favorable_R_pre_exit','max_adverse_R_pre_exit','censored_source_count','corporate_ledger_verified','historic_issuer_pit_verified','provider_volume_contract_verified']


def sha(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
 return h.hexdigest()


def zsource(path:Path):
 if sha(path)!=PROVENANCE[path.name]:raise ValueError('Source ZIP SHA mismatch '+str(path))
 z=zipfile.ZipFile(path)
 if z.testzip():raise ValueError('ZIP CRC mismatch')
 return z


def valid(r):
 try:
  o,h,l,c,v,m=(float(r[x]) for x in ('open','max','min','close','Trading_Volume','Trading_money'))
  return min(o,h,l,c,v,m)>0 and all(map(math.isfinite,(o,h,l,c,v,m))) and h>=max(o,l,c) and l<=min(o,h,c)
 except (KeyError,ValueError,TypeError):return False


def atr(bars:list[dict],i:int,n:int=14):
 if i<n:return None
 tr=[]
 for j in range(i-n+1,i+1):
  d=bars[j]
  prev=bars[j-1]
  if not valid(d) or not valid(prev):return None
  h,l,pc=float(d['max']),float(d['min']),float(prev['close'])
  tr.append(max(h-l,abs(h-pc),abs(l-pc)))
 return sum(tr)/len(tr)


def recent_confirmed_swing_low(bars:list[dict],i:int,back:int=30):
 # i = T signal index; only bars no later than T-1 and 2 following bars
 for j in range(i-3,max(2,i-back)-1,-1):
  lows=[float(bars[k]['min']) for k in (j-2,j-1,j,j+1,j+2)]
  if lows[2]<min(lows[0],lows[1],lows[3],lows[4]):return lows[2]
 return None


def prior_structure(bars:list[dict],i:int,ev:dict):
 """Pattern-specific, as-of structural support: lower of recent confirmed anchors.

 Return an actual observed historical low/zone, NOT an arbitrary % below entry.
 """
 p=bars[:i]
 if i<60:return None,'MISSING_60_VALID_SOURCE_WARMUP'
 def lo(k):return min(float(x['min']) for x in p[-k:])
 anchors=[]
 swing=recent_confirmed_swing_low(bars,i)
 if swing is not None:anchors.append((swing,'CONFIRMED_SWING_LOW'))
 if ev.get('pre_spring_reclaim')=='True':anchors.append((lo(6),'SPRING_PRIOR_6_LOW'))
 if ev.get('pre_bullish_fvg')=='True' and i>=4:
  anchors.append((float(p[-4]['max']),'PRIOR_FVG_SUPPORT_ZONE'))
 if ev.get('pre_pullback_ma10')=='True':anchors.append((lo(5),'TREND_PULLBACK_5_LOW'))
 if ev.get('pre_low_base_120')=='True':anchors.append((lo(20),'LOW_BASE_PRIOR20_SUPPORT'))
 # All events receive baseline local prior-20 support; shadow swing is preferred.
 anchors.append((lo(20),'PRIOR20_LOWER_SUPPORT'))
 anchors=[x for x in anchors if x[0]>0]
 if not anchors:return None,'NO_ASOF_SUPPORT'
 # Most recent swing supported. Otherwise use pattern-specific support anchor.
 if swing is not None:return swing,'CONFIRMED_SWING_LOW'
 for x in anchors:
  if x[1] in ('SPRING_PRIOR_6_LOW','PRIOR_FVG_SUPPORT_ZONE','TREND_PULLBACK_5_LOW','LOW_BASE_PRIOR20_SUPPORT'):
   return x
 return anchors[-1]


def volbin(x):
 for lo,hi,name in BINS:
  if lo<=x<hi:return name
 return 'INVALID'


def result(ev,p,st,reason,entry_i=None,entry=None,initial=None,anchor='',exit_i=None,exit_price=None,
           held=0,trail=None,mfe=None,mae=None):
 r={k:'' for k in OUT_FIELDS}
 r.update({'code':ev['code'],'date':ev['date'],'venue_current_2026':ev['venue_current_2026'],
  'signal_close':ev['signal_T_close'],'signal_multipler':ev['mult_any_max'],'volume_bucket':volbin(float(ev['mult_any_max'])),
  'pre_flags':','.join(k for k,v in ev.items() if k.startswith('pre_') and v=='True'),
  'source_event_condition':'T close red and >=2x of prior1/prior5/prior60',
  'policy':p['name'],'scenario_state':st,'reason':reason,
  'corporate_ledger_verified':'false','historic_issuer_pit_verified':'false',
  'provider_volume_contract_verified':'false',
  'structure_anchor':anchor,'held_days':held})
 if entry_i is not None:r['entry_date']=entry_i
 if entry is not None:r['entry_price']=round(entry,6)
 if initial is not None and entry is not None:
  risk=entry-initial
  r['initial_stop']=round(initial,6)
  r['initial_risk_pct']=round(100*risk/entry,6)
 if exit_i is not None:r['exit_date']=exit_i
 if exit_price is not None:r['exit_price']=round(exit_price,6)
 if trail is not None:r['stop_to_tomorrow']=round(trail,6)
 if mfe is not None:r['max_favorable_R_pre_exit']=round(mfe,6)
 if mae is not None:r['max_adverse_R_pre_exit']=round(mae,6)
 if entry and initial and exit_price is not None:
  risk=entry-initial
  r['gross_R']=(exit_price-entry)/risk
  r['net_R']=((exit_price-entry)-COST*entry)/risk
 return r


def simulate(bars,idx,ev,p,calendar_index):
 T=bars[idx]
 evday=T['date']
 if idx+1>=len(bars):return result(ev,p,'RIGHT_CENSORED','NO_TPLUS1_SOURCE')
 d1=bars[idx+1]
 if calendar_index.get(d1['date'],-1)-calendar_index.get(evday,-100)!=1:
  return result(ev,p,'RIGHT_CENSORED','NO_NEXT_OFFICIAL_SOURCE_SESSION')
 if not valid(d1):return result(ev,p,'RIGHT_CENSORED','NO_VALID_NEXT_OPEN')
 entry=float(d1['open']); ref=float(T['close'])
 if entry>ref*1.03:return result(ev,p,'NO_ENTRY','GAP_GT_3PCT')
 if entry>ref*1.01:return result(ev,p,'NO_ENTRY','OPEN_ABOVE_LIMIT_PLUS1PCT')
 A=atr(bars,idx)
 if A is None or A<=0:return result(ev,p,'INVALID_STRUCTURE','NO_VALID_ASOF_ATR')
 anchor,typ=prior_structure(bars,idx,ev)
 if anchor is None or not 0<anchor<entry:
  return result(ev,p,'INVALID_STRUCTURE','NO_VALID_PRE_ENTRY_STRUCTURE')
 # Only for confirmed breakout, high old support may be replaced by signal T low.
 # T low is known by T+1 entry. It is not a fixed %-of-entry stop.
 prior_hi=max(float(b['max']) for b in bars[idx-20:idx])
 breakout=float(T['close'])>prior_hi
 if breakout and (entry-anchor)/A>p['far_atr']:
  prevk=float(T['min'])
  if 0<prevk<entry:
   anchor,typ=prevk,'BREAKOUT_SIGNAL_COMPLETED_K_LOW_FAR_ANCHOR'
  else:
   return result(ev,p,'INVALID_STRUCTURE','FAR_STRUCTURE_AND_PREVIOUS_K_NOT_VALID')
 risk=entry-anchor
 if risk<0.25*A or risk>p['max_atr']*A:
  return result(ev,p,'INVALID_STRUCTURE','STRUCTURE_TOO_CLOSE_OR_FAR_IN_ATR')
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
  if not valid(b):
   r=result(ev,p,'RIGHT_CENSORED','BAD_SOURCE_BAR',d1['date'],entry,anchor,typ,held=held,trail=stop)
   r['initial_risk_atr']=round(risk/A,4);return r
  if calendar_index.get(b['date'],0)!=last_index+1:
   r=result(ev,p,'RIGHT_CENSORED','SOURCE_SESSION_GAP',d1['date'],entry,anchor,typ,held=held,trail=stop)
   r['initial_risk_atr']=round(risk/A,4);return r
  if j>idx+1:
   prevc=float(bars[j-1]['close'])
   if abs(float(b['open'])/prevc-1)>.25:
    r=result(ev,p,'RIGHT_CENSORED','POSSIBLE_CORPORATE_OR_PRICE_BREAK_GT25PCT',d1['date'],entry,anchor,typ,held=held,trail=stop)
    r['initial_risk_atr']=round(risk/A,4);return r
  last_index=calendar_index[b['date']]
  held+=1
  o,h,l,c=(float(b[k]) for k in ('open','max','min','close'))
  # Exit at OPEN if conditional time verdict confirmed previous EOD.
  # If open also gaps through effective stop, both orders execute at the
  # same open price; mark stop attribution for conservatism.
  if due_time:
   why='CONDITIONAL_DAY3_PROGRESS_TIME_NEXT_OPEN'
   if o<=stop:why='GAP_THROUGH_STOP_AT_TIME_EXIT_OPEN'
   r=result(ev,p,'EXIT_SIMULATED',why,d1['date'],entry,anchor,typ,b['date'],o,held,stop,
            (maxseen-entry)/risk,(minseen-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  if o<=stop:
   r=result(ev,p,'EXIT_SIMULATED','GAP_THROUGH_EFFECTIVE_STOP',d1['date'],entry,anchor,typ,b['date'],o,held,stop,
            (maxseen-entry)/risk,(minseen-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  if l<=stop:
   # The stop may have happened BEFORE this bar's high/low. Never credit
   # the day's high to an already-stopped trade (MFE lookahead).
   safe_favorable=max(maxseen,o)
   safe_adverse=min(minseen,stop)
   r=result(ev,p,'EXIT_SIMULATED','STRUCTURAL_STOP_TOUCHED_INTRADAY',d1['date'],entry,anchor,typ,b['date'],stop,held,stop,
            (safe_favorable-entry)/risk,(safe_adverse-entry)/risk);r['initial_risk_atr']=round(risk/A,4);return r
  minseen=min(minseen,l)
  maxseen=max(maxseen,h)
  # close-confirmed success => move structure for NEXT day only.
  progress=((c-entry)-COST*entry)/risk
  tomorrow=stop
  if c>highest_close and c>entry and c>float(T['max']):
   # Completed current day low is prior bar low for NEXT day.
   tomorrow=max(tomorrow,l)
  # At an EOD mark-to-market +1R (net) move defense to cost-adjusted breakeven.
  if progress>=p['breakeven_R']:
   tomorrow=max(tomorrow,entry*(1+COST))
  # EMA10/20 as moving protective stop candidates at EOD, not fixed-20 levels.
  if p['ema_trail'] and c>entry and j>=20:
   # Use at most 60 contiguous, recent completed valid bars, ensuring
   # EMA cannot be seeded from past emerging/previous-market source rows.
   begin=max(idx-59,j-59)
   recent=bars[begin:j+1]
   valid_recent=(len(recent)>=p['ema_trail'] and all(valid(x) for x in recent) and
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
 r=result(ev,p,'RIGHT_CENSORED',reason,d1['date'],entry,anchor,typ,held=held,trail=stop,
          mfe=(maxseen-entry)/risk,mae=(minseen-entry)/risk)
 r['initial_risk_atr']=round(risk/A,4)
 return r


def source_calendar(root):
 z=zsource(root/'P0_FinMind_Free_Six_Source_20261113.zip')
 d=json.loads(z.read('raw/01_trading_dates.json'))['data']
 days=sorted({r['date'] for r in d if '2023-01-01'<=r['date']<='2026-11-13'})
 return {v:i for i,v in enumerate(days)}


def write_csv(out,rows):
 with out.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=OUT_FIELDS,extrasaction='ignore');w.writeheader();w.writerows(rows)


def run(root,out,with_ema5=False):
 import numpy as np  # large private-source analysis only; isolated synthetic tests need no NumPy
 out.mkdir(exist_ok=False,parents=True)
 z=zsource(root/'TW_Year1_V13_First_Exploration_20261114_PRIVATE.zip')
 evs=list(csv.DictReader(io.StringIO(z.read('all_exploratory_signal_events_PRIVATE.csv').decode('utf-8'))))
 if len(evs)!=44883:raise ValueError('Frozen source signal count modified')
 bycode=defaultdict(list)
 for row in evs:bycode[row['code']].append(row)
 calendar=source_calendar(root)
 policies=[{'name':'STRUCT_R0_DAY3_0R_PREVK_EMA10','far_atr':2.5,'max_atr':4.0,'breakeven_R':1.0,'ema_trail':10,'minimum_progress_R':0,'observe_max':30},
           {'name':'STRUCT_R0_DAY3_0P5R_PREVK_EMA10','far_atr':2.5,'max_atr':4.0,'breakeven_R':1.0,'ema_trail':10,'minimum_progress_R':.5,'observe_max':30},
           {'name':'STRUCT_R0_DAY3_1R_PREVK_EMA10','far_atr':2.5,'max_atr':4.0,'breakeven_R':1.0,'ema_trail':10,'minimum_progress_R':1.0,'observe_max':30},
           {'name':'STRUCT_R0_DAY3_0R_PREVK_EMA20','far_atr':2.5,'max_atr':4.0,'breakeven_R':1.0,'ema_trail':20,'minimum_progress_R':0,'observe_max':30},
           {'name':'STRUCT_R0_DAY3_0R_PREVK_NO_EMA','far_atr':2.5,'max_atr':4.0,'breakeven_R':1.0,'ema_trail':0,'minimum_progress_R':0,'observe_max':30}]
 # Historical 5-policy output remains unchanged unless explicit --with-ema5.
 # The extra version keeps exactly the same entry price, initial structure,
 # day-3 <=0R time-exit test, EOD/next-session activation and trading costs.
 if with_ema5:
  policies.append({'name':'STRUCT_R0_DAY3_0R_PREVK_EMA5','far_atr':2.5,
                   'max_atr':4.0,'breakeven_R':1.0,'ema_trail':5,
                   'minimum_progress_R':0,'observe_max':30})
 results=[];found=set();allraw={};seen=set()
 for f,h in list(PROVENANCE.items())[:5]:
  zipf=zsource(root/f)
  man=json.loads(zipf.read('batch_manifest.json'))
  mapped={x['code']:x for x in man['observed']}
  for fname in zipf.namelist():
   if not fname.startswith('raw/') or not fname.endswith('.json'):continue
   code=fname.split('/')[-1][:-5]
   if code in seen:raise ValueError('Source duplicate code '+code)
   seen.add(code)
   b=zipf.read(fname)
   if hashlib.sha256(b).hexdigest()!=mapped[code]['raw_response_sha256']:
    raise ValueError('Source individual SHA changed')
   if code not in bycode:continue
   stock=json.loads(b)['data']
   stock.sort(key=lambda x:x['date'])
   indices={r['date']:i for i,r in enumerate(stock)}
   if len(stock)!=len(indices):raise ValueError('duplicate daily source')
   for ev in bycode[code]:
    i=indices.get(ev['date'])
    if i is None:raise ValueError('Event signal missing from original source '+code)
    if abs(float(stock[i]['close'])-float(ev['signal_T_close']))>1.e-6:
     raise ValueError('Original signal T close not equal event CSV')
    for p in policies:results.append(simulate(stock,i,ev,p,calendar))
   found.add(code)
 if found!=set(bycode):raise ValueError('Unmatched source events')
 results.sort(key=lambda x:(x['policy'],x['date'],x['code']))
 write_csv(out/'v13_dynamic_structural_all_events_PRIVATE.csv',results)
 data={'created_utc':'2026-11-14','source_event_total':len(evs),'policy_count':len(policies),
       'assumptions':policies,'source_provenance':PROVENANCE,
       'study_window':PERIOD,'all_historic_ordinary_issuer_pit_verified':False,
       'corporate_action_realized_entitlements_verified':False,
       'actual_limit_order_fills_verified':False,'official_tpex_volume_source_scope_verified':False,
       'has_structural_r0_not_fixed_pct':True,'has_conditional_day3_not_fixed_exit':True,
       'is_exploratory_not_investable':True,
       'data_snooping_control':'fixed candidate policies exploratory only; independent future years required'}
 summary=[]
 for p in policies:
  rs=[x for x in results if x['policy']==p['name']]
  cnt=collections.Counter(x['scenario_state'] for x in rs)
  exits=[x for x in rs if x['scenario_state']=='EXIT_SIMULATED']
  R=np.array([float(x['net_R']) for x in exits]);
  grp=[]
  for lo,hi,bn in BINS:
   sub=[x for x in rs if x['volume_bucket']==bn]
   ex=[float(x['net_R']) for x in sub if x['scenario_state']=='EXIT_SIMULATED']
   e=np.array(ex)
   grp.append({'bin':bn,'events_all':len(sub),'exits_simulated':len(ex),'mean_net_R_conditional':round(float(e.mean()),6) if len(e) else None,
              'median_net_R_conditional':round(float(np.median(e)),6) if len(e) else None,
              'positive_exit_share':round(float((e>0).mean()),5) if len(e) else None,
              'no_entry':sum(x['scenario_state']=='NO_ENTRY' for x in sub),
              'invalid_structure':sum(x['scenario_state']=='INVALID_STRUCTURE' for x in sub),
              'right_censored':sum(x['scenario_state']=='RIGHT_CENSORED' for x in sub),
              'unique_stocks':len(set(x['code'] for x in sub))})
  summary.append({'policy':p['name'],'source_events':len(rs),'outcome_counts':dict(cnt),
     'exits_simulated':len(exits),'mean_net_R_conditional':round(float(R.mean()),6) if len(R) else None,
     'median_net_R_conditional':round(float(np.median(R)),6) if len(R) else None,
     'win_fraction_of_sim_exits':round(float((R>0).mean()),5) if len(R) else None,
     'mean_net_R_by_volume':grp,'stop_anchor_counts':dict(collections.Counter(x['structure_anchor'] for x in rs))})
 data['analysis']=summary
 (out/'v13_dynamic_structural_summary.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True),encoding='utf-8')
 print(json.dumps({'source_events':len(evs),'results':len(results),'policies':[{k:v for k,v in r.items() if k in ('policy','outcome_counts','mean_net_R_conditional')} for r in summary]},ensure_ascii=False))
 return data

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--out',type=Path,required=True)
 p.add_argument('--with-ema5',action='store_true',help='Add a separately identified EMA5 T+1 defense, preserving the old 5-policy default')
 a=p.parse_args();run(a.root,a.out,with_ema5=a.with_ema5)