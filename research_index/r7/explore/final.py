from ov import *
from scipy.stats import norm,skew,kurtosis
import glob
def cores():
    b0=np.where(bB,np.where(bot,2.,1.),0); half=np.where(Sm,.5,1.); full_=np.where(Sm,0.,1.)
    return {'現行 B+I+底':(base,0,bB),'V1 現行+急跌減半':(base*half,0,None),'V2 拿掉I+急跌全出':(b0*full_,0,None),
            'V3 V1+月初期貨0.5x':(base*half,.5,bB&~Sm),'V4 V1+月初期貨1x':(base*half,1.,bB&~Sm),'V5 V4+底部3x':(np.where(base>=2,3.,base)*half,1.,bB&~Sm)}
def mk(e,q,g,fill='close1',cm=1.,margin=0.,w=None,lag=2):
    W=weights(e); 
    if margin: W[:,:2]*=(1-margin)
    r,t=run(D,W,fill,costmult=cm); o=overlay(tomw(1,3) if w is None else w,g,q,cost=.00014*cm,lag=lag) if q else 0
    return r+o,t
def dsr(r,N,varsr):
    sr=(r-.01/252).mean()/r.std(); g=.5772; s0=np.sqrt(varsr)*((1-g)*norm.ppf(1-1/N)+g*norm.ppf(1-1/(N*np.e))); T=len(r)
    return norm.cdf((sr-s0)*np.sqrt(T-1)/np.sqrt(1-skew(r)*sr+(kurtosis(r,fisher=False)-1)/4*sr**2)),s0*np.sqrt(252)
def show(rows,cols=('cagr','mdd','mar','worst_y','sharpe','sortino','pf_m','pf_d','cagr15','mdd15','uw_days','uw_pct')):
    print(pd.DataFrame([{'':a,**{k:round(float(s.get(k,np.nan)),2) for k in cols},**x} for a,s,x in rows]).to_string(index=False))
if __name__=='__main__':
    C=cores()
    for fill in FILL:
        print('##',fill); rows=[]
        for k,(e,q,g) in C.items():
            r,t=mk(e,q,g,fill); st=stats(r[I],dt[I],t[I],e[S:][I]); a=stats(r,dt); win=(((tomw(1,3)[S:])&(np.r_[False,False,(g if g is not None else bB)[:-2]][S:]))[I]); nw=((win.astype(int)[1:]-win.astype(int)[:-1])==1).sum()/21 if q else 0
            rows.append((k,st,{'pf_t':round(st['pf_t'],1),'ETF次/年':round(st['tpy'],1),'期貨進場/年':round(nw,1),'2000起 cagr':round(a['cagr'],1),'mdd00':round(a['mdd'],1)}))
        show(rows)
    print('## 成本、滯後、保證金、權重敏感度 (open1)'); rows=[]
    for k,(e,q,g) in C.items():
        for nm,kw in (('成本×2',dict(cm=2)),('成本×3',dict(cm=3)),('期貨保留現金',dict(margin=.2*q))):
            if nm=='期貨保留現金' and not q: continue
            r,_=mk(e,q,g,'open1',**kw); rows.append((k+' '+nm,stats(r[I],dt[I]),{}))
    show(rows)
    print('## 分段 open1 年化/回落'); out={}
    for k,(e,q,g) in C.items():
        r,_=mk(e,q,g,'open1'); 
        for a,b in (('2000','2006'),('2006','2010'),('2010','2015'),('2015','2020'),('2020','2023'),('2023','2027')):
            m=(dt>=a)&(dt<b); s=stats(r[m],dt[m]); out.setdefault(k,{})[a+'-'+str(int(b)-1)]=f"{s['cagr']:.1f}/{s['mdd']:.1f}"
    print(pd.DataFrame(out).T.to_string())
    print('## 拿掉單一年份（open1，2006起年化）'); out={}
    for k,(e,q,g) in C.items():
        r,_=mk(e,q,g,'open1')
        for y in ('2009','2020','2024','2025','2026'):
            m=I&(yr!=int(y)); out.setdefault(k,{})[y]=round((np.prod(1+r[m])**(252/m.sum())-1)*100,1)
        m=I&~np.isin(yr,[2009,2020,2025]); out[k]['三年全拿']=round((np.prod(1+r[m])**(252/m.sum())-1)*100,1)
    print(pd.DataFrame(out).T.to_string())
    print('## 逐年 open1'); print(pd.DataFrame({k:(group_ret(mk(e,q,g,'open1')[0][I],pd.Series(dt[I]).str[:4])*100).round(1) for k,(e,q,g) in C.items()}).to_string())
