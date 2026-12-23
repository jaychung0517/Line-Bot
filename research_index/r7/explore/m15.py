from lab import *
L=Lab('m15_exec')
ex=X['tx_c1324']/np.r_[np.nan,X['tx_c1344'][:-1]]; est=np.where(np.isfinite(ex),np.r_[c[0],c[:-1]]*ex,c)
# 盤中估計訊號：T 日 13:24 台指期推估收盤，其餘用真實歷史
def base_est(k=60,**kw):
    out=np.empty(n)
    return out
import numpy as _n
def nowcast(f):
    """逐日：前面用真實收盤、當天用估計值。EMA 遞迴可直接算；波動與高點亦可。"""
    e=[None]
# 近似：直接以估計值算 B 狀態轉換（EMA 用真實昨日 EMA＋今日估計）
def ema_now(sp):
    e=ema(c,sp); a=2/(sp+1); return np.r_[c[0],(1-a)*e[:-1]]+np.r_[0,a*est[1:]]
def full_now():
    e60,e200,e20=ema_now(60),ema_now(200),ema_now(20)
    r=np.r_[0,c[1:]/c[:-1]-1]; rn=np.r_[0,est[1:]/c[:-1]-1]
    v=np.full(n,np.nan)
    for i in range(20,n): v[i]=np.std(np.r_[r[i-19:i],rn[i]],ddof=1)*np.sqrt(252)*100
    hi=pd.Series(c).rolling(252,min_periods=1).max().to_numpy(); hin=np.maximum(np.r_[c[0],pd.Series(c).rolling(251,min_periods=1).max().to_numpy()[:-1]],est)
    b=hyst(est,e60*.98,e60*1.02,True); 
    from research_index.r7.sig import _bottom
    return np.where(_bottom(est,hin,e20,25.)&b,np.maximum(i_expo(b,est>e200,v),2.),i_expo(b,est>e200,v))
now=full_now(); print('13:24 訊號與收盤訊號不同天數',(np.abs(now-base)[S:]>.01).sum(), 'est err sd',np.nanstd((est/c-1)[S+300:])*1e4)
for f in FILL: L.add('close signal/'+f,base,f)
L.add('13:24 signal/close0',now,'close0')
bB_=b_state(c)
for f in FILL: L.add('B only/'+f,bB_*1.,f)
for f in FILL: L.add('0050',np.ones(n),f)
for f in FILL: L.add('cost x3/'+f,base,f,costmult=3)
L.show()
