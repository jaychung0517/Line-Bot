import json,os,datetime as D
import numpy as np,pandas as pd
S=os.environ['V1R_DATA']   # 資料夾：raw/（research_index.fetch 下載）、intl/（Yahoo 日線 y_*.json）、raw/twse90.json
def fm(n): return pd.DataFrame(json.load(open(f'{S}/raw/{n}.json'))['data'])
def yh(k):
    r=json.load(open(f'{S}/intl/y_{k}.json'))['chart']['result'][0]; q=r['indicators']['quote'][0]; off=r['meta']['gmtoffset']
    x=pd.DataFrame({'date':[str(D.datetime.fromtimestamp(a+off,D.UTC).date()) for a in r['timestamp']],'open':q['open'],'close':q['close'],'adj':r['indicators'].get('adjclose',[{}])[0].get('adjclose',q['close'])})
    return x.dropna().drop_duplicates('date',keep='last').reset_index(drop=True),r
def etf(sid,div,split):
    p=fm(f'TaiwanStockPrice_{sid}'); p=p[p.close>0].sort_values('date').reset_index(drop=True)
    p.loc[p.open<=0,'open']=np.nan
    f=np.ones(len(p)); ix={d:i for i,d in enumerate(p.date)}
    for d,x in list(div.items())+list(split.items()): f[ix[d]]*=x
    mult=np.append(np.cumprod(f[::-1])[::-1][1:],1.)
    return pd.DataFrame({'date':p.date,'raw':p.close,'c':p.close*mult,'o':p.open*mult})
def load(end='2026-12-01',l2_fee=.02,l2_sim_all=False):
    t=fm('TaiwanStockPrice_TAIEX'); t=t[t.close>0][['date','open','close']]
    dv=fm('TaiwanStockDividendResult_0050'); div={r.date:r.after_price/r.before_price for r in dv.itertuples()}
    e=etf('0050',div,{'2025-06-18':1/4}); l=etf('00631L',{},{'2026-03-31':1/22})
    tr=fm('TaiwanStockTotalReturnIndex_TAIEX')[['date','price']].rename(columns={'price':'tr'})
    x=t.merge(tr,'left','date').merge(e.rename(columns={'raw':'r5','c':'c5','o':'o5'}),'left','date').merge(l.rename(columns={'raw':'r2','c':'c2','o':'o2'}),'left','date')
    fx=fm('TaiwanFuturesDaily_TX'); fx=fx[(fx.trading_session=='position')&fx.contract_date.str.fullmatch(r'\d{6}')&(fx.close>0)&(fx.open>0)&(fx.volume>0)].sort_values(['date','contract_date'])
    prev=fx.set_index(['date','contract_date']).close.to_dict(); fr=fx.groupby('date').first()
    x['txc']=x.date.map(fr.contract_date); pd_=x.date.shift()
    x['on_tx']=[ (fr.open[d]/prev[(p,c)]-1) if isinstance(c,str) and (p,c) in prev else np.nan for d,p,c in zip(x.date,pd_,x.txc)]
    x=x[x.date<=end].reset_index(drop=True)
    pr=x.close.pct_change(); trr=x.tr.pct_change().where(x.date>'2003-01-02'); trr=trr.fillna(pr+.034/252)
    x['on_ix']=x.open/x.close.shift()-1
    on=x.on_tx.where(x.date>='2001-01-01').fillna(x.on_ix)
    for k,lev,fee,cc,oo in (('5',1,.0043,'c5','o5'),('2',2,l2_fee,'c2','o2')):
        first=x[cc].first_valid_index(); c=x[cc].ffill(); real=c.pct_change()
        rs=lev*trr-fee/252; use=real.where(x.index>first,rs)
        if l2_sim_all and k=='2': use=rs
        x['R'+k]=use.fillna(0)
        # 隔夜
        o=x[oo]; ro=(o/c.shift()-1); sus=x[cc].isna()&(x.index>first)
        ov=ro.where(x.index>first, lev*on)
        if l2_sim_all and k=='2': ov=lev*on
        ov=ov.where(~sus,0.).fillna(0)
        x['N'+k]=ov; x['sus'+k]=sus
    x['trr']=trr
    return x
