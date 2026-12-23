import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from prep import *
x,s,i0,d,R,N,sus=get(); E=np.column_stack([s['e0'],s['e1']])[i0:]; rng=np.random.default_rng(3)
for mode in('open1','close1'):
  for a in('2006','2015'):
    r,_=vec.vsim(R,N,sus,E,mode); q=r[d>=a]; n=len(q); l=np.log1p(q); df=l[:,1]-l[:,0]
    nz=df-df.mean(); L=20; v=(nz**2).mean()+2*sum((1-k/(L+1))*(nz[k:]*nz[:-k]).mean() for k in range(1,L+1)); t=df.mean()/(v/n)**.5
    B=3000; dA=[];dD=[];dS=[]
    for _ in range(B//500):
        K=500; idx=np.empty((n,K),int); idx[0]=rng.integers(n,size=K); new=rng.random((n,K))<1/20; rn=rng.integers(n,size=(n,K))
        for i in range(1,n): idx[i]=np.where(new[i],rn[i],(idx[i-1]+1)%n)
        u0,u1=vec.st(q[idx,0]),vec.st(q[idx,1]); dA.append(u1['ann']-u0['ann']); dD.append(u1['mdd']-u0['mdd']); dS.append(u1['sh']-u0['sh'])
    dA,dD,dS=map(np.concatenate,(dA,dD,dS)); print(mode,a,'NW t',round(t,2),'年化差90%CI',np.percentile(dA,[5,50,95]).round(2),'P(>0)',(dA>0).mean().round(3),'回落較淺P',(dD>0).mean().round(3),'夏普差P',(dS>0).mean().round(3),flush=True)
