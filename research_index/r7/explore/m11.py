from lab import *
spx,vix,qqq,spy=X['spx'],X['vix'],X['qqq'],X['spy']
# 原始美股訊號（美股自己的日曆，再對齊）——這裡用已對齊序列近似
def usb(p,n,bd): return b_state(np.nan_to_num(p,nan=p[np.isfinite(p)][0]),n,bd,bd)
W0=weights(base); cash=1-W0[:,:2].sum(1)
L=Lab('m11_us_cash'); L.add('base',base)
def put(W0,w,col,sig,scale=1.0):
    W=W0.copy(); W[:,col]=np.where(sig,w*scale,0); return W
for nm,col,p in (('SPY',2,spy),('QQQ',3,qqq)):
  L.add(nm+' always',put(W0,cash,col,np.ones(n,bool)))
  for n_,bd in ((60,.02),(100,.02),(120,.03),(150,.03),(200,.0),(200,.02),(200,.03)):
    L.add(f'{nm} EMA{n_}±{bd}',put(W0,cash,col,usb(p,n_,bd)))
for n_,bd in ((60,.02),(120,.03),(200,.02)):
    a=usb(spy,n_,bd); q=usb(qqq,n_,bd); W=W0.copy(); W[:,2]=cash*a*.5; W[:,3]=cash*q*.5; L.add(f'half EMA{n_}±{bd}',W)
L.show(); w=L.wf(); L.save()
# 美股條件當 B 的閘門 / 加碼的閘門
L=Lab('m10_us_gate'); L.add('base',base)
for nm,sig in (('SPX>200',spx>ema(spx,200)),('SPX B60',usb(spx,60,.02)),('QQQ>200',qqq>ema(np.nan_to_num(qqq,nan=qqq[80]),200)),('VIX<20',vix<20),('VIX<25',vix<25),('VIX<30',vix<30),('VIX<MA',vix<pd.Series(vix).rolling(60,min_periods=5).mean().to_numpy()*1.2)):
    L.add(nm+': lever only if',np.where(sig,base,np.minimum(base,1)))
    L.add(nm+': I only if',np.where(sig|bot,base,np.minimum(base,1)))
    L.add(nm+': exit band 4% if ok', assemble(hyst(c,ema(c,60)*np.where(sig,.96,.98),ema(c,60)*1.02,True)))
    L.add(nm+': reentry band 0 if ok', assemble(hyst(c,ema(c,60)*.98,ema(c,60)*np.where(sig,1.0,1.02),True)))
    L.add(nm+': not ok->0.5x', np.where(sig,base,base*.5))
L.show(); L.wf(); L.save()
