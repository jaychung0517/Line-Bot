import sys
from research_index.r7.core import *; from research_index.r7.sig import *
import itertools
pd.set_option('display.width',260,'display.max_columns',40,'display.max_rows',500,'display.max_colwidth',70)
D=load(); S=D.start; dt=D.date[S:]; I=dt>='2006'; c=D.c; n=len(c); X=D.x
yr=np.array([int(d[:4]) for d in dt])
class Lab:
    def __init__(s,name): s.name=name; s.rows=[]; s.R=[]; s.T=[]; s.E=[]; s.lab=[]
    def add(s,label,W,fill='close1',**k):
        W=weights(W) if np.asarray(W).ndim==1 else W
        r,t=run(D,W,fill,**k); e=(W[:,0]+2*W[:,1]+W[:,2]+W[:,3]+W[:,4])[S:]
        st=stats(r[I],dt[I],t[I],np.abs(W[S:,:]).sum(1)[I]); f=stats(r,dt); st['mar_all']=f['mar']; st['mdd_all']=f['mdd']; st['cagr_all']=f['cagr']
        s.rows.append({'v':label,**st}); s.R.append(r); s.T.append(t); s.E.append(e); s.lab.append(label)
    def show(s,sort=None,top=None):
        d=pd.DataFrame(s.rows); 
        if sort: d=d.sort_values(sort,ascending=False)
        if top: d=d.head(top)
        print(f'== {s.name} ({len(s.rows)})'); print(d[['v','cagr','mdd','mar','worst_y','sharpe','pf_m','pf_t','cagr15','mdd15','tpy','uw_days','cagr_all','mdd_all','mar_all']].round(2).to_string(index=False))
    def wf(s,crit='mar',idx=None):
        R=np.array(s.R).T; ix=np.arange(R.shape[1]) if idx is None else np.array(idx); w,p=walk_forward(R[:,ix],dt,crit=crit)
        st=stats(w,dt[I]); print(f'  WF[{crit}]',{k:round(float(st[k]),2) for k in ('cagr','mdd','mar','worst_y','sharpe','pf_m','cagr15','mdd15')},[s.lab[ix[k]] for _,k in p][::4]); return w
    def save(s): np.savez_compressed(f'reg/{s.name}.npz',R=np.array(s.R).astype('f4'),lab=np.array(s.lab))
base=baseline(c); bB=b_state(c); vol20=rvol(c); bull=c>ema(c,200); bot=bottom(c,25)
def assemble(b,eI=None,on=None,lev=2.,volx=None,bl=None,**k):
    eI=i_expo(b,bull if bl is None else bl,vol20 if volx is None else volx,**k) if eI is None else eI
    return np.where((bot if on is None else on)&b,np.maximum(eI,lev),eI)
