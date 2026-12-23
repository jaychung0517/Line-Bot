from lab import *
L=Lab('m18_scale')
for f in FILL:
  for k in (1,1.1,1.25,1.5):
    e=base*k; W=weights(np.minimum(e,2)); W[:,4]=np.maximum(e-2,0); L.add(f'{f} base×{k}',W,f)
  for bl in (2.5,3):
    e=np.where(bot&bB,bl,base); L.add(f'{f} 底{bl}x',weights(e),f)
  for cap in (2.,): 
    for tg in (20,25,30): e=assemble(bB,target=tg,cap=cap); L.add(f'{f} I cap2 t{tg}',e,f)
L.show(); L.save()
L=Lab('m22_trend'); L.add('base',base); sc=pd.Series(c)
def don(N,M):
    hi=sc.rolling(N).max().shift(1).to_numpy(); lo=sc.rolling(M).min().shift(1).to_numpy(); st=np.zeros(n,bool); cur=True
    for i in range(n):
        if cur and c[i]<lo[i]: cur=False
        elif not cur and c[i]>hi[i]: cur=True
        st[i]=cur
    return st
T={}
for N,M in ((40,20),(60,40),(60,60),(90,60),(120,60)): T[f'don{N}/{M}']=don(N,M)
for a,b in ((10,60),(20,60),(20,120),(5,60)): T[f'x{a}/{b}']=ema(c,a)>ema(c,b)*1.0
for k in (60,120,250): T[f'mom{k}']=np.nan_to_num(c/sc.shift(k).to_numpy()-1,nan=1)>0
for k,v in T.items(): L.add(k,assemble(v)); L.add(k+' & B',assemble(v&bB)); L.add(k+' | B',assemble(v|bB)); L.add('avg('+k+',B)',(assemble(v)+base)/2)
vote=np.mean([bB]+list(T.values()),axis=0)
for th in (.4,.5,.6): L.add(f'vote>{th}',assemble(vote>th))
L.add('vote prop',np.round(vote*4)/4*np.where(bot,2,1))
L.show('mar',25); L.wf(); L.save()
# 權益回落控制：策略自身回落 > x 時降碼
L=Lab('m20_ddctl'); L.add('base',base)
r0,_=run(D,base); eq=np.r_[np.ones(S),np.cumprod(1+r0)]
for look in (60,120,250):
  d=eq/pd.Series(eq).rolling(look,min_periods=1).max().to_numpy()-1
  for x in (.08,.12,.16):
    for q in (.5,1.0):
      L.add(f'dd{look}>{x} → {q}x上限',np.where(d<-x,np.minimum(base,q),base)); 
  m=pd.Series(eq).rolling(look,min_periods=1).mean().to_numpy(); L.add(f'權益<MA{look} →1x上限',np.where(eq<m,np.minimum(base,1),base))
L.show(); L.wf(); L.save()
# 單日大跌／確認天數
L=Lab('m21_exitspeed'); L.add('base',base); rr=np.r_[0,c[1:]/c[:-1]-1]*100; sd=pd.Series(rr).rolling(60).std().shift(1).to_numpy(); e60,e20=ema(c,60),ema(c,20)
for k in (2,2.5,3):
  shock=(rr<-k*sd)
  for m_ in (1.,1.5):
    st=np.zeros(n,bool); cur=False
    for i in range(n):
        if shock[i] and c[i]<e20[i]: cur=True
        elif cur and c[i]>e20[i]: cur=False
        st[i]=cur
    L.add(f'急跌>{k}σ且<EMA20 → 上限{m_-1 if m_==1. else 1}x',np.where(st,np.minimum(base,0. if m_==1. else 1.),base))
for q in (0.,1.):
  L.add(f'<EMA20 → 上限{q}x(加碼只在>EMA20)',np.where(c<e20,np.minimum(base,max(q,0)),base))
for w in (2,3): 
  lo=c<e60*.98; hi=c>e60*1.02; lo2=pd.Series(lo).rolling(w).min().fillna(0).to_numpy()>0; hi2=pd.Series(hi).rolling(w).min().fillna(0).to_numpy()>0
  for nm,a,b in (('出',lo2,hi),('進',lo,hi2),('進出',lo2,hi2)):
    st=np.zeros(n,bool); cur=True
    for i in range(n):
        if cur and a[i]: cur=False
        elif not cur and b[i]: cur=True
        st[i]=cur
    L.add(f'{nm}需連{w}日',assemble(st))
h1=assemble(b_state(c,60,.0,.0)); h2=assemble(b_state(c,60,.02,.02)); h3=assemble(b_state(c,60,.04,.02)); L.add('分批 0/2/4%',(h1+h2+h3)/3); L.add('分批 2/4%',(h2+h3)/2); L.add('分批 0/2%',(h1+h2)/2)
L.show(); L.wf(); L.save()
