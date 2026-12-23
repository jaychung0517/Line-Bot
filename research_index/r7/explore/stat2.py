from final import *
from ev import boot
# 登錄表：close1 所有試過的組合
fs=[f for f in sorted(glob.glob('reg/*.npz')) if 'open' not in f and 'close0' not in f and 'm18' not in f]
R=[];lab=[]
for f in fs:
    z=np.load(f,allow_pickle=False); R.append(z['R']); lab+= [f[4:-4]+'|'+x for x in z['lab']]
R=np.concatenate(R)[:,I].T.astype(float)
_,u=np.unique(np.round(R,7),axis=1,return_index=True); R=R[:,u]; lab=[lab[k] for k in u]
print('不重複組數(不含成交時點版本)',R.shape[1])
sr=(R.mean(0)-.01/252)/R.std(0); print('夏普分布(年化) 平均',(sr.mean()*15.87).round(2),'標準差',(sr.std()*15.87).round(3),'最大',(sr.max()*15.87).round(2),lab[int(sr.argmax())])
C=cores(); 
for k,(e,q,g) in C.items():
    r=mk(e,q,g)[0][I]
    for N in (700,1700): p,s0=dsr(r,N,sr.var()); print(k,f'DSR(N={N})',round(p,4),'門檻夏普',round(s0,2),end=' ; ')
    print()
# White Reality Check：等波動化後相對現行版的超額（夏普差），穩定區塊自助
b=mk(*C['現行 B+I+底'])[0][I]; Z=R/R.std(0)*b.std()-b[:,None]; keep=Z.std(0)>1e-9; Z=Z[:,keep]; m=len(b); d=Z.mean(0)
rng=np.random.default_rng(3); L_=60; mx=[]
for _ in range(500):
    ix=((rng.integers(0,m,m//L_+1)[:,None]+np.arange(L_))%m).ravel()[:m]; cnt=np.bincount(ix,minlength=m)
    mx.append((cnt@Z/m-d).max())
print('Reality check p(最佳組合的風險調整後優勢)',np.mean(np.array(mx)>=d.max()).round(3), '最佳',np.array(lab)[keep][d.argmax()])
for k,(e,q,g) in list(C.items())[1:]:
    r=mk(e,q,g)[0][I]; z=r/r.std()*b.std()-b; print(k,'單獨檢定：同波動下年超額%',(z.mean()*25200).round(2),'p≈',np.mean([ (z[((rng.integers(0,m,m//L_+1)[:,None]+np.arange(L_))%m).ravel()[:m]].mean()-z.mean())>=z.mean() for _ in range(2000)]).round(3),'  全族最大值校正p',np.mean(np.array(mx)>=z.mean()).round(3))
for fill in ('close1','open1'):
    rb=mk(*C['現行 B+I+底'],fill)[0][I]
    for k,(e,q,g) in list(C.items())[1:]:
        o=boot(mk(e,q,g,fill)[0][I],rb,B=1500); print(fill,k,'ΔCAGR 90%CI',np.round(np.quantile(o[:,0],[.05,.5,.95])*100,1),'P>0',(o[:,0]>0).mean().round(2),'ΔMDD中位',np.round(np.median(o[:,1])*100,1),'P(較淺)',(o[:,1]>0).mean().round(2))
rb=mk(*C['現行 B+I+底'],'close1')[0][I]
for f in ('open1','close0'):
    o=boot(mk(*C['現行 B+I+底'],f)[0][I],rb,B=1500); print('同規則',f,'vs close1',np.round(np.quantile(o[:,0],[.05,.5,.95])*100,1),(o[:,0]>0).mean().round(2),'MDD較淺',(o[:,1]>0).mean().round(2))
ro=mk(*C['現行 B+I+底'],'open1')[0][I]; o=boot(mk(*C['現行 B+I+底'],'close0')[0][I],ro,B=1500); print('close0 vs open1',np.round(np.quantile(o[:,0],[.05,.5,.95])*100,1),(o[:,0]>0).mean().round(2),'MDD較淺',(o[:,1]>0).mean().round(2))
