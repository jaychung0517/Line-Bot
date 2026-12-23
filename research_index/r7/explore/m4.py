from lab import *
L=Lab('m4_volband'); L.add('base',base); e60=ema(c,60)
for vn in (20,60):
  v=np.nan_to_num(rvol(c,vn),nan=20)/100/np.sqrt(252)
  for k in (1.0,1.5,2.0,2.5):
    for ku in (.5,1,1.5):
      dn=np.clip(k*v,.005,.06); up=np.clip(k*ku*v,.005,.06)
      L.add(f'vol{vn} k{k} ku{ku}',assemble(hyst(c,e60*(1-dn),e60*(1+up),True)))
L.show(); L.wf(); L.save()
# fast re-entry: B 出場後，若站上 EMA20 且自低點反彈/創 N 日新高 先回來
@nb.njit(cache=True)
def reentry(c,b,fast,hiN,lofast,mode):
    n=len(c); o=np.zeros(n,nb.boolean); r=False
    for i in range(1,n):
        if b[i]: r=False
        else:
            if r and c[i]<lofast[i]: r=False
            elif not r and not b[i-1] and c[i]>=hiN[i]*(1-1e-12) and c[i]>fast[i]: r=True
        o[i]=r
    return o
L=Lab('m5_reentry'); L.add('base',base)
sc=pd.Series(c)
for f in (10,20):
  for N in (5,10,20):
    for w in (0.5,1.0):
      r=reentry(c,bB,ema(c,f),sc.rolling(N).max().to_numpy(),ema(c,f)*.98,0); L.add(f'EMA{f} high{N} w{w}',np.where(r,w,base))
r=reentry(c,bB,ema(c,20),sc.rolling(5).max().to_numpy(),ema(c,20)*.98,0)
for w in (1.,1.5,2.):
  L.add(f'only after dd25 w{w}',np.where(r&bot,w,base))
L.show(); L.wf(); L.save()
