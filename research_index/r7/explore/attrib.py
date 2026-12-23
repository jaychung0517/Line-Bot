import sys
from research_index.r7.core import *; from research_index.r7.sig import *
import itertools
pd.set_option('display.width',250,'display.max_columns',40,'display.max_rows',200)
D=load(); s=D.start; dt=D.date[s:]; i=dt>='2006'; c=D.c
from research_index.strategies5 import KINDS
# WF 重現
import research_index.strategies6 as S6
f=pd.DataFrame({'date':D.date,'taiex_close':c})
combos=[(k,x,l) for (k,x) in KINDS for l in (1.5,1.8,2.0)]
E=[S6.combined_exposure(f,kind=k,x=x,bottom_lever=l) for k,x,l in combos]
RT=[run(D,e) for e in E]; R=np.array([a for a,_ in RT]).T
wf,p=walk_forward(R,dt); T=np.array([b for _,b in RT]).T; EE=np.array([e[s:] for e in E]).T
yr=np.array([int(d[:4]) for d in dt]); sel=dict(p)
tw=np.array([T[j,sel[yr[j]]] for j in range(len(dt)) if yr[j]>=2006]); ew=np.array([EE[j,sel[yr[j]]] for j in range(len(dt)) if yr[j]>=2006])
rows={'WF 現行':stats(wf,dt[i],tw,ew)}
print([ (y,combos[k]) for y,k in p])
np.save('wf_base.npy',wf)
bh=np.zeros((len(c),5)); bh[:,0]=1
b=b_state(c); parts={'0050':np.ones(len(c)),'B':b*1.0,'B+I':i_expo(b,c>ema(c,200),rvol(c)),'B+底':np.where(bottom(c,25)&b,2.,b*1.0),'B+I+底':baseline(c),
 'I only':i_expo(np.ones(len(c),bool),c>ema(c,200),rvol(c)),'底 only':np.where(bottom(c,25),2.,1.)}
for k,e in parts.items():
    r,t=run(D,e); rows[k]=stats(r[i],dt[i],t[i],e[s:][i])
print(pd.DataFrame(rows).T.round(2).to_string())
e=parts['B+I+底'];r,t=run(D,e); eq=np.cumprod(1+r); 
# drawdowns
pk=np.maximum.accumulate(eq); dd=eq/pk-1; res=[]; j=0
while j<len(dd):
    if dd[j]<0:
        k=j
        while k<len(dd) and dd[k]<0: k+=1
        m=j+int(np.argmin(dd[j:k])); res.append((dt[j-1],dt[m],dt[k] if k<len(dd) else 'open',round(dd[m]*100,1),k-j)); j=k
    else: j+=1
print(pd.DataFrame(sorted(res,key=lambda z:z[3])[:10],columns=['peak','trough','rec','dd','days']).to_string())
# trades
sg=segments(e[s:]); x=pd.DataFrame({'d':dt,'r':np.log1p(r),'sg':sg,'e':e[s:],'c':c[s:]})
g=x[x.sg>=0].groupby('sg').agg(a=('d','first'),z=('d','last'),n=('d','size'),ret=('r',lambda v:np.expm1(v.sum())*100),emax=('e','max'),c0=('c','first'),c1=('c','last'))
g['next_c0']=g.c0.shift(-1); g['miss%']=(g.next_c0/g.c1-1)*100   # 出場後→買回價差（正＝買貴了）
print(g.round(2).to_string())
print('賣低買高次數',(g['miss%']>0).sum(),'平均',g['miss%'][g['miss%']>0].mean(),'買低',(g['miss%']<0).sum(),g['miss%'][g['miss%']<0].mean())
