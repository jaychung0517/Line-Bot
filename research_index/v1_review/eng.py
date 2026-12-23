import numpy as np,pandas as pd
FEE=.001425*.28; TAX=.001
def weights(E):
    E=np.asarray(E,float); w5=np.where(E<=1,E,2-E); w2=np.where(E<=1,0,E-1); return np.column_stack([w5,w2])
def sim(x,E,mode='open1',fee=FEE,tax=TAX,slip=0.,cash=.01,start='2000-01-04',lim=False):
    """逐日部位帳：T 日收盤的 E 決定目標；open1=T+1 開盤成交、close1=T+1 收盤成交、close0=T 日收盤成交。只在目標改變時交易。"""
    d=x.date.values; i0=int(np.searchsorted(d,start)); W=weights(E)
    R=x[['R5','R2']].values; N=x[['N5','N2']].values; sus=x[['sus5','sus2']].values.any(1)
    h=np.array([1.,0.]); c=0.; eq=np.ones(len(x)); cur=np.array([1.,0.]); ntr=0; turn=0.; pend=None; trd=[]
    rc=cash/252
    def rebalance(h,c,w):
        V=h.sum()+c
        # 解出扣完成本後的淨值 V'，使 h'=w*V'
        Vn=V
        for _ in range(30):
            dl=w*Vn-h; cost=(np.clip(dl,0,None).sum()*(fee+slip)+np.clip(-dl,0,None).sum()*(fee+tax+slip)); Vn=V-cost
        dl=w*Vn-h
        return w*Vn, Vn*(1-w.sum()), np.abs(dl).sum()/V
    for t in range(i0+1,len(x)):
        c*=1+rc
        if mode=='open1':
            tgt=W[t-1]
            if np.abs(tgt-cur).max()>1e-12 and not sus[t]:
                h=h*(1+N[t]); h,c,q=rebalance(h,c,tgt); cur=tgt; ntr+=1; turn+=q; trd.append((d[t],q)); h=h*(1+R[t])/(1+N[t])
            else: h=h*(1+R[t])
        else:
            h=h*(1+R[t]); tgt=W[t-1] if mode=='close1' else W[t]
            if np.abs(tgt-cur).max()>1e-12 and not sus[t]:
                h,c,q=rebalance(h,c,tgt); cur=tgt; ntr+=1; turn+=q; trd.append((d[t],q))
        eq[t]=h.sum()+c
    s=pd.Series(eq[i0:],index=d[i0:]); s.attrs=dict(trades=trd); return s
def stats(eq,a='2006-01-01',b='2099',rf=.01):
    r=eq.pct_change().dropna(); r=r[(r.index>=a)&(r.index<=b)]; e=(1+r).cumprod(); n=len(r)
    dd=(e/np.maximum(e.cummax(),1)-1).min(); y=((1+r).groupby(r.index.str[:4]).prod()-1); m=((1+r).groupby(r.index.str[:7]).prod()-1)
    tr=[q for q in eq.attrs.get('trades',[]) if a<=q[0]<=b]
    return dict(ann=(e.iloc[-1]**(252/n)-1)*100,mdd=dd*100,worst=y.min()*100,pf=m[m>0].sum()/-m[m<0].sum(),sharpe=(r.mean()*252-rf)/(r.std()*252**.5),tpy=len(tr)/(n/252),turn=sum(q[1] for q in tr)/(n/252)),y*100
