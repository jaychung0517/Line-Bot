import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from mydata import *; import mysig,eng,vec
x=load(); s=mysig.signals(x.close.tolist()); i0=int(np.searchsorted(x.date.values,'2000-01-04')); d=x.date.values[i0:]
R=x[['R5','R2']].values[i0:]; N=x[['N5','N2']].values[i0:]; sus=x[['sus5','sus2']].values.any(1)[i0:]
E=np.column_stack([s['e0'],s['e1']])[i0:]
for m in('open1','close1','close0'):
    r,_=vec.vsim(R,N,sus,E,m); q=eng.sim(x,s['e1'],m).pct_change().fillna(0).values; print(m,np.abs(r[:,1]-q).max(),{k:v.round(2) for k,v in vec.st(r[d>='2006']).items()})
print('--- 子期間 open1 (現行,V1)')
r,ntr=vec.vsim(R,N,sus,E)
for a,b in(('2000','2006'),('2006','2015'),('2015','2099'),('2015','2020'),('2020','2099'),('2000','2099')):
    z=(d>=a)&(d<b); print(a,b,{k:v.round(2) for k,v in vec.st(r[z]).items()})
print('--- 滑價（每邊）')
for sl in(0,.0005,.001,.0015,.002,.003,.004):
    r1,_=vec.vsim(R,N,sus,E,slip=sl); u=vec.st(r1[d>='2006']); w=vec.st(r1[d>='2015']); print(f'{sl*1e4:.0f}bp',{k:v.round(2) for k,v in u.items()},'2015+',{k:v.round(2) for k,v in w.items()})
print('--- 正2模擬 drag 敏感/現金利率'); 
for cr in(0,.01,.02): print(cr,{k:v.round(2) for k,v in vec.st(vec.vsim(R,N,sus,E,cash=cr)[0][d>='2006']).items()})
