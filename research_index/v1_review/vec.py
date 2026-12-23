import numpy as np
from eng import FEE,TAX
def vsim(R,N,sus,E,mode='open1',fee=FEE,tax=TAX,slip=0.,cash=.01):
    """E: n×K 目標曝險（T 日收盤決定）。R/N: n×2 全日／隔夜報酬（0050、正2）。回傳 n×K 日報酬。第 0 列為起始日，起始部位 100% 0050。"""
    n,K=E.shape; W5=np.where(E<=1,E,2-E); W2=np.where(E<=1,0,E-1)
    h5=np.ones(K); h2=np.zeros(K); c=np.zeros(K); c5=np.ones(K); c2=np.zeros(K); r=np.zeros((n,K)); V0=np.ones(K); ntr=np.zeros((n,K),bool)
    b=fee+slip; s=fee+tax+slip
    for t in range(1,n):
        c=c*(1+cash/252); g5,g2=1+R[t,0],1+R[t,1]
        if mode=='open1': a5,a2=1+N[t,0],1+N[t,1]
        else: a5,a2=g5,g2
        h5=h5*a5; h2=h2*a2; j=t if mode=='close0' else t-1
        do=(np.abs(W5[j]-c5)+np.abs(W2[j]-c2)>1e-12)&(not sus[t])
        if do.any():
            V=h5+h2+c; Vn=V.copy()
            for _ in range(6):
                d5=W5[j]*Vn-h5; d2=W2[j]*Vn-h2
                Vn=V-(np.maximum(d5,0)+np.maximum(d2,0))*b-(np.maximum(-d5,0)+np.maximum(-d2,0))*s
            h5=np.where(do,W5[j]*Vn,h5); h2=np.where(do,W2[j]*Vn,h2); c=np.where(do,Vn*(1-W5[j]-W2[j]),c)
            c5=np.where(do,W5[j],c5); c2=np.where(do,W2[j],c2); ntr[t]=do
        h5=h5*(g5/a5); h2=h2*(g2/a2); V1=h5+h2+c; r[t]=V1/V0-1; V0=V1
    return r,ntr
def st(r,rf=.01):
    e=np.cumprod(1+r,0); n=len(r); pk=np.maximum(np.maximum.accumulate(e,0),1)
    return dict(ann=(e[-1]**(252/n)-1)*100,mdd=(e/pk-1).min(0)*100,sh=(r.mean(0)*252-rf)/(r.std(0,ddof=1)*252**.5))
