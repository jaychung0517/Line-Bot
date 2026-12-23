from lab import *
vix=X['vix']; vm=pd.Series(vix).ewm(span=5).mean().to_numpy()
L=Lab('m17_vixlever'); L.add('base',base); b0=np.where(bot&bB,2.,bB*1.)
L.add('B+底 (no I)',b0)
for nm,v in (('VIX',vix),('VIX5',vm)):
  for a,b in ((20,17),(20,20),(18,18),(22,18),(25,20)):
    on=hyst(-v,-np.full(n,b*1.)-0,-np.full(n,a*1.)-0,False)  # placeholder
    st=np.zeros(n,bool); cur=False
    for i in range(n):
        if not cur and v[i]>a: cur=True
        elif cur and v[i]<b: cur=False
        st[i]=cur
    for lv in (1.5,2.):
        L.add(f'{nm}>{a}(<{b}) {lv}x, no I',np.where(bB&st,np.maximum(b0,lv),b0))
        L.add(f'{nm}>{a}(<{b}) {lv}x + I',np.where(bB&st,np.maximum(base,lv),base))
L.show('mar'); L.wf(); L.save()
