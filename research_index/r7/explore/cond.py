from lab import *
r=np.r_[c[1:]/c[:-1]-1,0]; r1=np.r_[r[1:],0]      # r1: T+1收→T+2收 （可做到）; r: T收→T+1收
on=np.r_[D.Ron[1:,4],0]; idd=np.r_[D.Rid[1:,4],0]
m=np.arange(n)>=S
def t(name,mask):
    k=mask&m; a=k&(D.date>='2013'); b=k&(D.date<'2013')
    f=lambda z,q: f'{z[q].mean()*1e4:6.1f}({z[q].mean()/z[q].std()*np.sqrt(max(q.sum(),1)):4.1f})'
    print(f'{name:34s} n={k.sum():5d} r0 {f(r,k)} r1 {f(r1,k)} | <2013 {f(r,b)} ≥2013 {f(r,a)} | 隔夜 {f(on,k)} 日盤 {f(idd,k)}')
e20,e60,e200=ema(c,20),ema(c,60),ema(c,200)
t('all',np.ones(n,bool)); t('B in',bB); t('B out',~bB); t('B out & >200',~bB&bull); t('B out & <200',~bB&~bull); t('B in&bull',bB&bull); t('B in&~bull',bB&~bull)
rr=pd.Series(c).pct_change()
up=rr.clip(lower=0).ewm(alpha=.5).mean(); dnn=(-rr.clip(upper=0)).ewm(alpha=.5).mean(); rsi2=(100*up/(up+dnn)).to_numpy()
ret5=(c/pd.Series(c).shift(5)-1).to_numpy()*100; dv=vol20/np.sqrt(252)
for nm,st in (('in',bB),('out',~bB)):
    for lo,hi in ((0,5),(5,20),(20,80),(80,95),(95,101)): t(f'B {nm} rsi2 {lo}-{hi}',st&(rsi2>=lo)&(rsi2<hi))
    z=(c/e20-1)*100/dv
    for lo,hi in ((-99,-3),(-3,-1.5),(-1.5,0),(0,1.5),(1.5,3),(3,99)): t(f'B {nm} (c/e20)/σ {lo}~{hi}',st&(z>=lo)&(z<hi))
q=[np.nanquantile(vol20[S:],k) for k in (.2,.4,.6,.8)]; vb=np.digitize(np.nan_to_num(vol20,nan=15),q)
for k in range(5): t(f'B in vol q{k}',bB&(vb==k)); 
for k in range(5): t(f'B out vol q{k}',~bB&(vb==k)); 
bs=X['basis']; bz=(bs-pd.Series(bs).rolling(20,min_periods=5).mean().shift(1).to_numpy())*100
for nm,st in (('in',bB),('out',~bB)):
    for lo,hi in ((-9,-1),(-1,-.3),(-.3,.3),(.3,1),(1,9)): t(f'B {nm} basis z {lo}~{hi}',st&(bz>=lo)&(bz<hi))
usr=np.nan_to_num(X['spy']/np.r_[np.nan,X['spy'][:-1]]-1)*100
dom=pd.Series(D.date).str[:7]; pos=dom.groupby(dom).cumcount().to_numpy(); rev=dom.groupby(dom).cumcount(ascending=False).to_numpy()
t('TOM(last2-first3) in',bB&((rev<=2)|(pos<=2))); t('TOM out',~bB&((rev<=2)|(pos<=2))); t('non TOM in',bB&~((rev<=2)|(pos<=2))); t('non TOM out',~bB&~((rev<=2)|(pos<=2)))
mo=pd.Series(D.date).str[5:7].astype(int).to_numpy()
for k in range(1,13): t(f'month {k} (B in)',bB&(mo==k))
vx=X['vix']
for lo,hi in ((0,15),(15,20),(20,25),(25,30),(30,99)): t(f'B in VIX {lo}-{hi}',bB&(vx>=lo)&(vx<hi)); t(f'B out VIX {lo}-{hi}',~bB&(vx>=lo)&(vx<hi))
