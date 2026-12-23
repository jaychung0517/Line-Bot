import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from prep import *
x,s,i0,d,R,N,sus=get(); e0=s['e0'][i0:]; al=(s['alarm']&s['b'])[i0:]; z=d>='2006'; K=2000; rng=np.random.default_rng(7)
c=x.close.values[i0:]; em=pd.Series(x.close).ewm(span=20,adjust=False).mean().values[i0:]; ret=x.close.pct_change().values[i0:]; h=s['b'][i0:]
sg=[q for q in segs(al) if d[q[0]]>='2006']; lens=[b-a for a,b in sg]; pre=al&~z; V1=np.where(al,e0*.5,e0)
runend=np.zeros(len(d),int); 
for a,b in segs(h): runend[a:b]=b
def rand_fixed(pool):
    m=pre.copy(); used=pre.copy()
    for L in rng.permutation(lens):
        for _ in range(500):
            a=rng.choice(pool)
            if a+L<=runend[a] and not used[max(a-1,0):a+L+1].any(): m[a:a+L]=True; used[a:a+L]=True; break
    return m
def rand_release(pool):
    m=pre.copy(); c0=0
    for a in rng.permutation(pool):
        if m[a] or m[a-1]: continue
        b=a+1
        while b<runend[a] and c[b]<=em[b] and not m[b]: b+=1
        m[a:b]=True; c0+=1
        if c0==len(sg): break
    return m
P1=np.flatnonzero(h&z); P2=np.flatnonzero(h&z&(c<em)); P3=np.flatnonzero(h&z&(c<em)&(ret<0)); P4=np.flatnonzero(h&z&(c<em)&(ret<-.01))
b,_=vec.vsim(R,N,sus,np.column_stack([e0,V1])); u=vec.st(b[z]); da,dm,ds=[u[k][1]-u[k][0] for k in('ann','mdd','sh')]; print('V1-現行',round(da,2),round(dm,2),round(ds,3))
w=sys.argv[1]
for nm,fn in ((('P1 隨機持有日',lambda:rand_fixed(P1)),('P2 隨機持有且<EMA20',lambda:rand_fixed(P2))) if w=='a' else (('P3 跌日且<EMA20→站回EMA20解除',lambda:rand_release(P3)),('P4 跌>1%且<EMA20→站回解除',lambda:rand_release(P4)))):
    M=np.column_stack([fn() for _ in range(K)]); days=(M&z[:,None]).sum(0); r,_=vec.vsim(R,N,sus,np.where(M,e0[:,None]*.5,e0[:,None])); q=vec.st(r[z]); A,D,H=q['ann']-u['ann'][0],q['mdd']-u['mdd'][0],q['sh']-u['sh'][0]
    print(nm,'pool',{'P1':len(P1),'P2':len(P2),'P3':len(P3),'P4':len(P4)}[nm[:2]],'平均天數',days.mean().round(0),'年化差 中位',np.median(A).round(2),'5-95%',np.percentile(A,[5,95]).round(2),'P(隨機>=V1)',(A>=da).mean(),'| 回落差中位',np.median(D).round(2),'P>=',(D>=dm).mean(),'| 夏普P>=',(H>=ds).mean(),flush=True)
