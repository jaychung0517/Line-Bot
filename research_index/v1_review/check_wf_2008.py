import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from prep import *; import itertools
x,s,i0,d,R,N,sus=get(); C=x.close; c=C.values; n=len(c); em={k:C.ewm(span=k,adjust=False).mean().values for k in(20,60,200)}; r=C.pct_change().fillna(0); hi=C.rolling(252,min_periods=1).max().values
def bottom(cond,conf):
    on=np.zeros(n,bool); st=0; low=pk=0.
    for i in range(n):
        if st==2 and (c[i]>=pk or c[i]<low): st=0
        elif st==1:
            low=min(low,c[i]); 
            if c[i]>conf[i]: st=2; pk=hi[i]
        if st==0 and cond[i]: st=1; low=c[i]
        on[i]=st==2
    return on
KD=[(c<=hi*(1-q/100),em[20]) for q in(15,20,25,30)]+[(c<em[200]*.95,em[60]),(c/em[60]-1<=-.10,em[20])]
base=[np.where(bottom(*k)&s['b'],np.maximum(s['i'],lv),s['i']) for k in KD for lv in(1.5,1.8,2.)]
print('base[8]==現行',np.abs(base[8]-s['e0']).max())
def shock(k,w):
    sd=r.rolling(w).std().shift(1).values; a=False; o=np.zeros(n,bool)
    for i in range(n):
        if r.values[i]<-k*sd[i] and c[i]<em[20][i]: a=True
        elif c[i]>em[20][i]: a=False
        o[i]=a
    return o
G=[(k,w) for k in(1.5,2.,2.5,3.,3.5) for w in(40,60,90,120,180)]; SH={g:shock(*g) for g in G}
CUT=(0.,.25,.5,.75); mult=[('none',np.ones(n))]+[((g,ct),np.where(SH[g],ct,1.)) for g in G for ct in CUT]
V6=sum(SH[(k,w)].astype(int) for k in(2.,2.5,3.) for w in(60,120))
yr=np.array([int(q[:4]) for q in d])
def wf(r,crit,Y0=2006):
    lg=np.log1p(r); EQ=np.cumsum(lg,0); pk=np.maximum.accumulate(EQ,0); DD=np.minimum.accumulate(np.expm1(EQ-pk),0); o=[];p=[]
    cs=np.cumsum(r,0); c2=np.cumsum(r*r,0)
    for y in range(Y0,2027):
        i=np.flatnonzero(yr<y)[-1]; an=np.expm1(EQ[i]*252/(i+1))
        if crit=='mar': sc=an/np.maximum(-DD[i],.01)
        elif crit=='ann': sc=an
        else: m=cs[i]/(i+1); sc=m/np.sqrt(c2[i]/(i+1)-m*m)
        k=int(np.argmax(sc)); p.append(k); o.append(r[yr==y,k])
    return np.concatenate(o),p
def show(nm,q):
    u=vec.st(np.column_stack([q])); dd=d[yr>=2006]; w=vec.st(np.column_stack([q[dd>='2015']])); print(f"{nm:<36}年化 {u['ann'][0]:.2f} 回落 {u['mdd'][0]:.2f} 夏普 {u['sh'][0]:.2f} | 2015+ {w['ann'][0]:.2f} / {w['mdd'][0]:.2f}",flush=True)
cur=np.array(base).T[i0:]; hv=np.where(V6>=3,.5,1.)[i0:,None]

rB,_=vec.vsim(R,N,sus,cur*hv); rA,_=vec.vsim(R,N,sus,cur); Y=list(range(2006,2027))
def cat(r,p): return np.concatenate([r[yr==y,k] for y,k in zip(Y,p)])
pb=wf(rB,'mar')[1]; pa=wf(rA,'mar')[1]
for nm,r,p in(('V1',rB,pb),('現行',rA,pa)):
    for a in itertools.product((5,8),(5,8),(5,8),(8,11)):
        q=list(p); q[0],q[1],q[2],q[10]=a; u=vec.st(cat(r,q)[:,None]); print(nm,a,'<-實選' if q==list(p) else '',u['ann'].round(2),u['mdd'].round(2))
def sc(r,y,k): i=np.flatnonzero(yr<y)[-1]; e=np.cumprod(1+r[:i+1,k]); return ((e[-1]**(252/(i+1))-1)/-(e/np.maximum.accumulate(e)-1).min()).round(4)
for y in(2006,2007,2008,2009,2016): print(y,'MAR V1 #5,#8,#11',[sc(rB,y,k) for k in(5,8,11)],'現行',[sc(rA,y,k) for k in(5,8,11)])
