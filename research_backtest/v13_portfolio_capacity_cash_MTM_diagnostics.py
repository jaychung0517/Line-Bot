"""V1.3 source-only portfolio capital-ledger diagnostics, NOT investable return ranking.

Compare human-manageable 3/5/8/10 position ceilings (NOT 12). Retain full
44,883-signal single-event research independently. Mark open positions at
source EOD close, do not make right-censored positions magically exit or
recycle their cash. Daily cash is explicitly tracked; no same-day exit reuse.
Corporate actions, venue PIT, odd-lot matching, real stop fills unverified.
"""
from __future__ import annotations
import argparse,collections,csv,io,json,math,zipfile,hashlib
from pathlib import Path
from typing import Callable
from research_backtest import v13_entry_relaxation_replay as source

CAPS=(3,5,8,10)
RANKS=('tclose_volume_ratio','prior20_liquidity')
ENTRY_POLICIES=source.ENTRY_POLICIES
EMAS=source.EMAS
STARTING_CASH=300000.0
MAX_EXPOSURE=1.00
BUY_FEE=0.0004
SELL_FEE=0.0034
STUDY_GATE='PORTFOLIO_SOURCE_ACCOUNTING_DIAGNOSTIC_NO_RELATIVE_CAP_RETURN_RANKING'


def source_prices(root:Path, needed_codes:set[str])->dict:
    """Read only needed original OHLCV members from pinned owner-private ZIPs."""
    price={}
    for fname in list(source.old.PROVENANCE)[:5]:
        z=source.old.zsource(root/fname)  # whole-original SHA + ZIP CRC
        manifest=json.loads(z.read('batch_manifest.json'))
        rec={x['code']:x for x in manifest['observed']}
        for code in needed_codes:
            member=f'raw/{code}.json'
            if member not in z.namelist():continue
            raw=z.read(member)
            if hashlib.sha256(raw).hexdigest()!=rec[code]['raw_response_sha256']:
                raise ValueError('Raw source SHA mismatch: '+code)
            data=json.loads(raw)['data']
            hist={}
            for q in data:
                day=q['date']
                if day in hist:raise ValueError('Source has duplicate code-day')
                if source.old.valid(q):hist[day]=float(q['close'])
            price[code]=hist
        z.close()
    if set(price)!=needed_codes:
        raise ValueError('Missing private source price member for some filled stock codes')
    return price


def valid_candidate(r:dict)->bool:
    """Eligibility depends only on source entry day's known information.

    C's day-low touch is hypothetical: its use can never be claimed a real fill.
    A/B open assumes the opening auction has sufficient eligible liquidity.
    """
    if r['scenario_state'] not in ('EXIT_SIMULATED','RIGHT_CENSORED'):
        return False
    try:
        px=float(r['entry_price'])
    except (ValueError,TypeError):return False
    return math.isfinite(px) and px>0


def price_mark(hist:dict,day:str,entryday:str,entryprice:float)->tuple[float,bool]:
    """Last known source mark as of this close; stale sources counted explicitly."""
    if day<entryday:raise ValueError('Mark before entry')
    # No future price: quote at day or most recent previous source report.
    eligible=[d for d in hist if entryday<=d<=day]
    if not eligible:
        return entryprice,True
    last=max(eligible)
    return hist[last],last!=day


def run_ledger(variant:list[dict], signals:dict, cal:list[str], hist:dict,
               cap:int,rank:str,capital:float=STARTING_CASH)->dict:
    if cap not in CAPS or rank not in RANKS:raise ValueError('Unsupported cap/rank')
    if len(set(cal))!=len(cal) or cal!=sorted(cal):raise ValueError('Bad source calendar')
    nextday={cal[i]:cal[i+1] for i in range(len(cal)-1)}
    groups=collections.defaultdict(list)
    for r in variant:
        k=(str(r['code']),str(r['date']))
        info=signals.get(k)
        if info is None:raise ValueError('Missing as-of-T signal')
        day=nextday.get(str(r['date']))
        if not day:continue
        groups[day].append((r,info))
    cash=capital
    positions=[]
    completed=[]
    pending_exit_cash=0.0
    skipped_full=0;skipped_cash=0;skipped_same_code=0
    eligible_offers=0;selected=0;oddlot_entries=0;one_lot_impossible=0
    possible_touch_selected=0;untradeable_cash=0
    cumulative_stale_marks=0;maximum_open=0;lowest_cash=capital
    min_equity=float('inf');peak_equity=capital;maxdd=0.0
    mean_cash=0.0;mean_occupied=0.0;days_evaluated=0
    ledger=[]
    for day in cal:
        if day < min(groups,default='9999'):continue
        # Settlement rule in this model: any completed exit's cash becomes
        # available strictly the following source market session.
        cash+=pending_exit_cash;pending_exit_cash=0.0
        start_cash=cash
        # Existing positions including exits TODAY hold a slot during today's
        # opening/conditional limit selection; don't use intraday unknown order.
        active={x['code'] for x in positions}
        # Available asset value is prior day close; today close is not known
        # when choosing the new entrants. This version keeps a fixed maximum
        # principal commitment 100% of initial capital and adds a cash floor (buy fees must also be covered).
        invested=sum(x['buy_notional'] for x in positions)
        daily=sorted(groups[day],key=lambda pair:(-float(pair[1]['mult_any_max']) if rank=='tclose_volume_ratio' else -float(pair[1]['prior20_avg_money']),str(pair[0]['code'])))
        # Total risk-budget per chosen position, with real INTEGER shares.
        per_slot=capital*MAX_EXPOSURE/cap
        for r,info in daily:
            if not valid_candidate(r):continue
            eligible_offers+=1
            code=str(r['code'])
            if code in active:
                skipped_same_code+=1;continue
            if len(positions)>=cap:
                skipped_full+=1;continue
            entry=float(r['entry_price'])
            budget=min(per_slot,(capital*MAX_EXPOSURE-invested),cash/(1+BUY_FEE))
            shares=int(math.floor(budget/entry)) if entry>0 else 0
            if shares<=0:
                skipped_cash+=1;continue
            if shares<1000:one_lot_impossible+=1
            if shares%1000:oddlot_entries+=1
            buy_cost=shares*entry*(1+BUY_FEE)
            if buy_cost>cash+1e-7:
                skipped_cash+=1;continue
            cash-=buy_cost;invested+=shares*entry
            rec={'code':code,'signal_date':str(r['date']),
                 'entry_date':day,'entry_price':entry,
                 'entry_time_type':('T_PLUS_1_UNTIMED_INTRADAY_LIMIT_TOUCH_UNCONFIRMED'
                     if 'DAILY_LOW_TOUCH' in str(r.get('entry_certainty',''))
                     else 'T_PLUS_1_OPEN_AUCTION_SIMULATED'),
                 'initial_structure_stop':r.get('initial_stop'),
                 'structure_anchor':r.get('structure_anchor'),
                 'last_simulation_stop_asof_censor':r.get('stop_to_tomorrow'),
                 'source_censor_reason':r.get('reason'),
                 'original_signal_close':r.get('signal_close'),
                 'shares':shares,'buy_cost':buy_cost,'buy_notional':shares*entry,
                 'exit_date':str(r['exit_date']) if r.get('exit_date') not in ('',None) and str(r.get('exit_date'))!='nan' else None,
                 'exit_price':float(r['exit_price']) if r.get('exit_price') not in ('',None) and str(r.get('exit_price'))!='nan' else None,
                 'entry_certainty':str(r.get('entry_certainty')),
                 'source_status':r['scenario_state']}
            positions.append(rec);active.add(code);selected+=1
            if 'DAILY_LOW_TOUCH' in rec['entry_certainty']:
                possible_touch_selected+=1
        # End of day: predeclared simulated exits get booked after potential
        # purchases; cash cannot be reused until next day. No future-based
        # exit of C touch at entry unless its scenario says it exits TODAY.
        ongoing=[]
        for p in positions:
            if p['exit_date'] and p['exit_date']<=day:
                gross=p['shares']*p['exit_price']
                proceeds=gross*(1-SELL_FEE)
                pending_exit_cash+=proceeds
                p['pnl']=proceeds-p['buy_cost']
                completed.append(p)
            else:ongoing.append(p)
        positions=ongoing
        open_value=0.0;stale_today=0
        for p in positions:
            mark,stale=price_mark(hist[p['code']],day,p['entry_date'],p['entry_price'])
            open_value+=p['shares']*mark*(1-SELL_FEE)
            stale_today+=int(stale)
        cumulative_stale_marks+=stale_today
        # Mark to liquidation assumption includes sell-side fee but does NOT
        # manufacture a fill or release cash for censored holdings.
        equity=cash+pending_exit_cash+open_value
        if not math.isfinite(equity) or equity<=0:raise ValueError('Invalid portfolio equity')
        peak_equity=max(peak_equity,equity)
        maxdd=max(maxdd,1-equity/peak_equity)
        min_equity=min(min_equity,equity)
        maximum_open=max(maximum_open,len(positions))
        lowest_cash=min(lowest_cash,cash)
        mean_cash+=cash;mean_occupied+=len(positions);days_evaluated+=1
        if cash<-1e-6:raise ValueError('Overspent portfolio cash')
        if len(positions)>cap:raise ValueError('Capacity violation')
        ledger.append({'date':day,'cash_end':round(cash,2),
                       'pending_sells_available_next_session':round(pending_exit_cash,2),
                       'open_mark_liquidation':round(open_value,2),
                       'open_positions':len(positions),
                       'stale_quote_positions':stale_today,
                       'marked_account_equity':round(equity,2)})
    end_equity=ledger[-1]['marked_account_equity'] if ledger else capital
    actual_total_realized=sum(p.get('pnl',0) for p in completed)
    # Cost of still OPEN held shares matters and must not be called realized.
    pending=ledger[-1]['open_mark_liquidation'] if ledger else 0.0
    open_cost=sum(p['buy_cost'] for p in positions)
    status=STUDY_GATE
    # Separate owner-private open-position file. Never call a stale quote live,
    # never fabricate clock time from daily OHLCV and never auto-liquidate a
    # right-censored position. Exact as-of quote and its date are both kept.
    report_asof=ledger[-1]['date'] if ledger else None
    open_tracker=[]
    for pos in positions:
        px_hist=hist.get(pos['code'],{})
        eligible_dates=[d for d in px_hist if pos['entry_date']<=d<=report_asof]
        quote_date=max(eligible_dates) if eligible_dates else None
        quote_price=px_hist[quote_date] if quote_date else pos['entry_price']
        initial_stop=pos.get('initial_structure_stop')
        try:
            initial_stop=float(initial_stop)
            risk_per_share=pos['entry_price']-initial_stop
            if not math.isfinite(risk_per_share) or risk_per_share<=0:
                initial_stop=None;risk_per_share=None
        except (ValueError,TypeError):
            initial_stop=None;risk_per_share=None
        marked_after_exit_cost=quote_price*pos['shares']*(1-SELL_FEE)
        net_unrealized=marked_after_exit_cost-pos['buy_cost']
        open_tracker.append({
           'portfolio_capacity':cap,'ranking':rank,
           'signal_date':pos['signal_date'],'code':pos['code'],
           'simulated_entry_date':pos['entry_date'],
           'simulated_entry_time_type':pos['entry_time_type'],
           'exact_clock_time_known':False,
           'simulated_entry_price':pos['entry_price'],
           'initial_structure_stop':initial_stop,
           'structure_anchor':pos.get('structure_anchor'),
           'initial_risk_R0_per_share':risk_per_share,
           'last_source_simulator_stop_at_censor':pos.get('last_simulation_stop_asof_censor'),
           'simulated_shares':pos['shares'],
           'odd_lot_or_partial_board_lot':pos['shares']%1000!=0,
           'shares_below_one_board_lot':pos['shares']<1000,
           'simulated_buy_total_incl_fee':round(pos['buy_cost'],3),
           'source_status_at_last_simulation':pos['source_status'],
           'source_censor_reason':pos.get('source_censor_reason'),
           'entry_certainty':pos['entry_certainty'],
           'report_source_asof_date':report_asof,
           'last_available_quote_date':quote_date,
           'last_available_source_close':quote_price if quote_date else None,
           'quote_stale_at_report_asof':quote_date!=report_asof,
           'hypothetical_liquidation_value_after_sell_fee':round(marked_after_exit_cost,3),
           'unrealized_net_pnl_if_hypothetically_liquidated':round(net_unrealized,3),
           'unrealized_net_R_if_hypothetically_liquidated':
                round(net_unrealized/(pos['shares']*risk_per_share),5)
                if risk_per_share else None,
           'trade_exit_executed':False,
           'live_market_price_unverified':True,
           'issuer_pit_corporate_rights_unverified':True,
           'status':'OPEN_UNRESOLVED_HISTORICAL_SOURCE_TRACKER',
         })
    return {'cap':cap,'ranking':rank,'cash_initial':capital,
            'max_exposure_fraction':MAX_EXPOSURE,
            'simulated_odd_lots_allowed':True,
            'capital_per_slot':round(per_slot,2),
            'eligible_source_offers':eligible_offers,'orders_selected_hypothetical':selected,
            'closed_simulated_positions':len(completed),
            'still_open_source_censored_positions':len(positions),
            'still_open_book_cost':round(open_cost,2),
            'still_open_last_source_market_value_after_sell_fee':round(pending,2),
            'last_day_stale_quote_positions':ledger[-1]['stale_quote_positions'] if ledger else 0,
            'stale_quote_position_days':cumulative_stale_marks,
            'possible_intraday_daylow_touch_orders_assumed_filled':possible_touch_selected,
            'entries_less_than_one_board_lot':one_lot_impossible,
            'entries_with_oddlot_remainder':oddlot_entries,
            'skipped_due_to_max_positions':skipped_full,
            'skipped_due_to_cash':skipped_cash,
            'skipped_overlap_code':skipped_same_code,
            'simulated_realized_pnl_only_not_total_return':round(actual_total_realized,2),
            'last_available_source_MTM_equity_NOT_validated':round(end_equity,2),
            'last_available_source_MTM_change_NOT_validated':round(end_equity/capital-1,6),
            'source_closing_mtm_max_drawdown_NOT_validated':round(maxdd,6),
            'average_idle_cash':round(mean_cash/max(1,days_evaluated),2),
            'average_held_positions':round(mean_occupied/max(1,days_evaluated),3),
            'last_day_cash':ledger[-1]['cash_end'] if ledger else capital,
            'accounting_principal_excess_investment':False,
            'rights_and_dividend_cash_share_ledger_verified':False,
            'PIT_delisted_universe_verified':False,
            'actual_oddlot_and_intraday_limit_fills_verified':False,
            'stale_marks_prevent_portfolio_return_ranking':bool(cumulative_stale_marks),
            'unbounded_signal_by_signal_research_preserved':True,
            'status':status,
            'equity_curve':ledger,'open_positions_tracking':open_tracker}


def run(source_zip:Path,event_csv:Path,root:Path,out:Path)->dict:
    if source.old.sha(source_zip)!=source.old.PROVENANCE[source_zip.name]:
        raise ValueError('Frozen 44,883 signals SHA invalid')
    with zipfile.ZipFile(source_zip) as z:
        signals=list(csv.DictReader(io.StringIO(z.read('all_exploratory_signal_events_PRIVATE.csv').decode('utf-8'))))
    if len(signals)!=44883:raise ValueError('Unexpected frozen events')
    signal_lookup={(r['code'],r['date']):r for r in signals}
    import pandas as pd  # only needed to process large private CSV, not synthetic CI
    df=pd.read_csv(event_csv,dtype={'code':str,'date':str},low_memory=False)
    if len(df)!=len(signals)*len(ENTRY_POLICIES)*len(EMAS):raise ValueError('Source variants incomplete')
    eligible=df[(df['scenario_state'].isin(('EXIT_SIMULATED','RIGHT_CENSORED')))&df['entry_price'].notna()]
    codes=set(eligible['code'].astype(str))
    print('VERIFYING_PRIVATE_SOURCE_QUOTES',len(codes),flush=True)
    hist=source_prices(root,codes)
    cal=sorted([d for d in source.old.source_calendar(root) if d>='2025-11-13' and d<='2026-11-13'])
    results=[];diagnostics=[];open_position_rows=[]
    for entry in ENTRY_POLICIES:
        for ema in EMAS:
            selected=df[(df['entry_policy']==entry)&(df['ema_period']==ema)]
            rows=selected.to_dict(orient='records')
            for rank in RANKS:
                for cap in CAPS:
                    r=run_ledger(rows,signal_lookup,cal,hist,cap,rank)
                    details=r.pop('equity_curve')
                    open_positions=r.pop('open_positions_tracking')
                    r['entry_policy']=entry;r['ema_period']=ema
                    results.append(r)
                    open_position_rows.extend([{'portfolio_variant':f'{entry}|EMA{ema}|{rank}|cap{cap}',
                            'entry_policy':entry,'ema_period':ema,**pos} for pos in open_positions])
                    diagnostics.append({'id':f'{entry}|EMA{ema}|{rank}|cap{cap}','curve':details})
            print('DONE_ENTRY_EMA',entry,ema,len(results),flush=True)
    out.mkdir(parents=True,exist_ok=True)
    tracker_path=out/'open_positions_tracking_PRIVATE.csv'
    if not open_position_rows:
        raise ValueError('No unresolved positions: report state separately rather than fabricate')
    tracker_fields=list(open_position_rows[0])
    with tracker_path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=tracker_fields,extrasaction='raise')
        writer.writeheader();writer.writerows(open_position_rows)
    meta={'status':STUDY_GATE,'source_signals':len(signals),
          'portfolio_variants':len(results),'cap_tested':[3,5,8,10],
          'max_investable_exposure':1.0,'odd_lots_supported_simulated':True,
          'open_positions_tracking_file':tracker_path.name,
          'open_positions_tracking_rows':len(open_position_rows),
          'no_cap_supersedes_independent_signal_R_study':True,
          'no_comparable_profit_ranking':True,
          'same_signal_A_B_C_and_EMA5_10_preserved':True,
          'historical_company_action_PIT_not_complete':True,
          'portfolio':results}
    (out/'capacity_3_5_8_10_cash_MTM_diagnostics.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'portfolio_daily_cash_MTM_curves_PRIVATE.json').write_text(json.dumps(diagnostics,ensure_ascii=False),encoding='utf-8')
    return meta


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--events',type=Path,required=True)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--root',type=Path,default=Path('/mnt/data'))
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    r=run(a.source,a.events,a.root,a.out)
    print('RESULTS',len(r['portfolio']),flush=True)

if __name__=='__main__':main()