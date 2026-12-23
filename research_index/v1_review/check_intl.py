import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from mydata import *; import mysig,vec,eng
rows=[];pool=[]
for k in 'KOSPI N225 HSI STI SENSEX ASX SPX NDX SOX DAX FTSE CAC BVSP'.split():
    x,_=yh(k); x=x[(x.close>0)&(x.date<='2026-12-22')].reset_index(drop=True); c=x.close.values; ret=x.close.pct_change().fillna(0); s=mysig.signals(c.tolist())
    dv=0 if k in('DAX','BVSP') else .025; R=np.column_stack([ret+dv/252-.0043/252,2*(ret+dv/252)-.02/252]); on=(x.open/x.close.shift()-1).fillna(0).values; okopen=((x.open-x.close.shift()).abs()/x.close<1e-6).mean()
    N=np.column_stack([on,2*on]); sus=np.zeros(len(x),bool); E=np.column_stack([s['e0'],s['e1']]); a=252; ns=((s['alarm']&s['b'])[a:]).sum(); m=(s['alarm']&s['b']).astype(int); sg=(np.diff(m)[a:]==1).sum()
    row=dict(mkt=k,start=x.date[a],yrs=round((len(x)-a)/252,1),maxabs=round(ret.abs().max()*100,1),open_eq_prev=round(okopen,2),segs=sg,days=ns)
    for mode in('close1','open1'):
        r,_=vec.vsim(R,N,sus,E,mode); r=r[a:]; u=vec.st(r); l=np.log1p(r); df=l[:,1]-l[:,0]
        row.update({mode+' 現行':u['ann'][0],mode+' V1':u['ann'][1],mode+' 差':u['ann'][1]-u['ann'][0],mode+' 回落現':u['mdd'][0],mode+' 回落V1':u['mdd'][1],mode+' 夏普差':u['sh'][1]-u['sh'][0]})
        if mode=='close1':
            z=x.date.values[a:]; pool.append(pd.Series(df,index=z,name=k))
    rows.append(row)
T=pd.DataFrame(rows).round(2); pd.set_option('display.width',300); print(T.to_string()); num=[c for c in T if '差' in c]; print(T[num].agg(['mean','median']).round(2).to_string()); print((T[num]>0).sum().to_dict(),'/',len(T)); print('回落較淺',(T['close1 回落V1']>T['close1 回落現']).sum(),(T['open1 回落V1']>T['open1 回落現']).sum())
P=pd.concat(pool,axis=1).sort_index(); P=P[P.index>='2000']; q=P.mean(axis=1); print('13國等權 2000+ 年化對數差%',q.mean()*25200,'t',q.mean()/q.std()*len(q)**.5)
