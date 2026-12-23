from ov import *
import sys as _s
fill=_s.argv[1]
SS={'無':np.ones(n),'半':np.where(Sm,.5,1.),'全':np.where(Sm,0.,1.)}
b=bB; eI=i_expo(b,bull,vol20); e0=b*1.
def fam(etf=True):
    R=[];lab=[];meta=[]
    for cn,e in (('B+I',eI),('B',e0)):
        for dd in (15,20,25,30):
            on=bottom(c,dd)&b
            for sn,sm in SS.items():
                for bl in ((2.,) if etf else (2.,2.5,3.)):
                    ex=np.where(on,np.maximum(e,bl),e)*sm; r,_=run(D,weights(ex),fill)
                    for q in ((0,) if etf else (0,.5,1.)):
                        g=bB if sn=='無' else bB&~Sm
                        R.append(r+(overlay(tomw(1,3),g,q) if q else 0)); lab.append((cn,dd,'S'+sn,bl,q))
    return np.array(R).T,lab
def pbo(R,S_=16,metric='sharpe'):
    m=R.shape[0]//S_*S_; B=R[:m].reshape(S_,-1,R.shape[1]); mu=B.sum(1); sq=(B**2).sum(1); ln=np.log1p(B).sum(1); T=B.shape[1]
    lam=[]
    for cs in itertools.combinations(range(S_),S_//2):
        a=np.array(cs); z=np.setdiff1d(np.arange(S_),a); k=len(a)*T
        f=lambda q:(mu[q].sum(0)/k)/np.sqrt(sq[q].sum(0)/k-(mu[q].sum(0)/k)**2)
        i,o=f(a),f(z); w=(o<=o[np.argmax(i)]).mean()*len(o)/(len(o)+1); w=min(max(w,1e-6),1-1e-6); lam.append(np.log(w/(1-w)))
    return np.mean(np.array(lam)<=0)
from scipy.stats import norm,skew,kurtosis
def dsr(r,N,varsr):
    sr=(r-.01/252).mean()/r.std(); g=.5772; s0=np.sqrt(varsr)*((1-g)*norm.ppf(1-1/N)+g*norm.ppf(1-1/(N*np.e))); T=len(r)
    return norm.cdf((sr-s0)*np.sqrt(T-1)/np.sqrt(1-skew(r)*sr+(kurtosis(r,fisher=False)-1)/4*sr**2)),s0*np.sqrt(252)
rows=[]

def rep(nm,r,**x): s=stats(r,dt[I]); rows.append({'':nm,**{k:round(float(s[k]),2) for k in ('cagr','mdd','mar','worst_y','sharpe','pf_m','pf_d','cagr15','mdd15')},**x})
for nm,etf in (('只用 ETF',True),('加期貨',False)):
    R,lab=fam(etf); 
    ib=lab.index(('B+I',25,'S無',2.,0)); base_ix=[k for k,l in enumerate(lab) if l[0]=='B+I' and l[2]=='S無' and l[3]==2. and l[4]==0]
    if etf: 
        rep('現行 固定參數',R[I,ib]); w,_=walk_forward(R[:,base_ix],dt); rep('現行 逐年滾動(dd4選1)',w)
    for crit in ('mar','sharpe','cagr'):
        w,p=walk_forward(R,dt,crit=crit); rep(f'{nm} {R.shape[1]}組 逐年滾動[{crit}]',w)
        print(nm,crit,[(y,)+lab[k] for y,k in p][::3])
    print(nm,'PBO(sharpe)',round(pbo(R),2))
print(fill); print(pd.DataFrame(rows).to_string(index=False))
