from lab import *
h,l,o=X['high'],X['low'],X['open']
park=np.sqrt((pd.Series(np.log(h/l)**2/(4*np.log(2)))).rolling(20).mean()*252)*100
gk=np.sqrt(pd.Series(.5*np.log(h/l)**2-(2*np.log(2)-1)*np.log(c/o)**2+np.log(o/np.r_[o[0],c[:-1]])**2).clip(lower=0).rolling(20).mean()*252)*100
ew=np.sqrt(pd.Series(np.r_[0,np.diff(np.log(c))]**2).ewm(span=30).mean()*252)*100
VV={'v20':vol20,'v10':rvol(c,10),'v60':rvol(c,60),'max20_60':np.fmax(vol20,rvol(c,60)),'park':park.to_numpy(),'gk':gk.to_numpy(),'ewma':ew.to_numpy()}
L=Lab('m7_vol'); L.add('base',base)
for k,v in VV.items():
  for tg in (15,20,25,30):
    for cap in (1.5,2.0): L.add(f'{k} t{tg} cap{cap}',assemble(bB,volx=v,target=tg,cap=cap))
L.show('mar',25); L.wf(); L.save()
L=Lab('m7b_floor'); L.add('base',base)   # 高波動時降到 1 倍以下；底部倍數也受波動限制
for k in ('v20','ewma','gk','max20_60'):
  v=VV[k]
  for tg in (20,25,30,35):
    for fl in (0.0,.5):
      for bt in (0,1.5,2.5):
        e=i_expo(bB,np.ones(n,bool),v,target=tg,cap=1.5,floor=fl)
        e=np.where(~bull&bB,np.minimum(e,1),e)
        lev=2. if bt==0 else np.clip(bt*tg/np.where(v>0,v,20),1,2); lev=np.broadcast_to(lev,n)
        lev=np.where(np.isfinite(lev),np.round(lev*4)/4,1)
        L.add(f'{k} t{tg} fl{fl} botcap{bt}',np.where(bot&bB,np.maximum(e,lev),e))
L.show('mar',25); L.wf(); L.save()
