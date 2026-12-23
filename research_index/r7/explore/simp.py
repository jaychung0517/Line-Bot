from final import *
s1=shock(2.5,120); half=lambda s:np.where(s,.5,1.)
rows=[]
for fill in FILL:
    for nm,s in (('6票',Sm),('單一k2.5w120',s1)):
        g=bB&~s
        for v,(e,q,m) in {'V1':(base*half(s),0,0),'V2':(np.where(bB&~s,np.where(bot,2.,1.),0),0,0),'V3':(base*half(s),.5,0),'V3保證金10%':(base*half(s),.5,.1),'V4':(base*half(s),1.,0),'V4保證金20%':(base*half(s),1.,.2),'V5 底2.5x+月初0.5x':(np.where(base>=2,2.5,base)*half(s),.5,0),'V5b 底3x+月初1x 保證金40%':(np.where(base>=2,3.,base)*half(s),1.,.4)}.items():
            W=weights(e); W[:,:2]*=1-m
            r,t=run(D,W,fill); r=r+(overlay(tomw(1,3),g,q) if q else 0); a=stats(r,dt); rows.append((f'{fill} {nm} {v}',stats(r[I],dt[I]),{'tpy':round((t[I]>.02).sum()/21,1),'c00':round(a['cagr'],1),'m00':round(a['mdd'],1)}))
show(rows,('cagr','mdd','mar','worst_y','sharpe','pf_m','cagr15','mdd15'))
# 曝險峰值與最糟單日
for v,(e,q) in {'現行':(base,0),'V3':(base*half(s1),.5),'V4':(base*half(s1),1.)}.items():
    W=weights(e); r,_=run(D,W,'open1'); r=r+(overlay(tomw(1,3),bB&~s1,q) if q else 0); k=np.argsort(r[I])[:4]; print(v,'最糟單日',[(dt[I][j],round(r[I][j]*100,1)) for j in k])
    o=overlay(tomw(1,3),bB&~s1,1.)
# studentized SPA
fs=[f for f in sorted(glob.glob('reg/*.npz')) if 'open' not in f and 'close0' not in f and 'm18' not in f]
R=np.concatenate([np.load(f)['R'] for f in fs])[:,I].T.astype(float); _,u=np.unique(np.round(R,7),axis=1,return_index=True); R=R[:,u]
b=run(D,base)[0][I]; Z=R/R.std(0)*b.std()-b[:,None]; Z=Z[:,Z.std(0)>1e-5]; m=len(b); d=Z.mean(0); L_=60
rng=np.random.default_rng(5); BB=np.array([np.bincount(((rng.integers(0,m,m//L_+1)[:,None]+np.arange(L_))%m).ravel()[:m],minlength=m) for _ in range(800)],float)
M=BB@Z/m-d; se=M.std(0); T=(d/se); mx=(M/se).max(1); print('SPA(標準化) 最大t',T.max().round(2),'p',(mx>=T.max()).mean().round(3))
for v,x in {'V1':(base*half(s1),0),'V3':(base*half(s1),.5),'V4':(base*half(s1),1.)}.items():
    r=run(D,x[0])[0]+(overlay(tomw(1,3),bB&~s1,x[1]) if x[1] else 0); r=r[I]; z=r/r.std()*b.std()-b; mm=BB@z/m-z.mean(); t=z.mean()/mm.std(); print(v,'t',t.round(2),'單獨p',(mm/mm.std()>=t).mean().round(3),'校正p',(mx>=t).mean().round(3))
