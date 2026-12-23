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
for mode in('open1','close1'):
    print('==',mode); rA,_=vec.vsim(R,N,sus,cur,mode); rB,_=vec.vsim(R,N,sus,cur*hv,mode)
    show('固定 現行',rA[yr>=2006,8]); show('固定 V1',rB[yr>=2006,8])
    show('滾動18 現行(核對5.2)',wf(rA,'mar')[0]); show('滾動18 V1(核對5.2)',wf(rB,'mar')[0])
    M=np.array([m for _,m in mult]).T[i0:]; rC,_=vec.vsim(R,N,sus,s['e0'][i0:,None]*M,mode)
    for cr in('mar','ann','sh'):
        q,p=wf(rC,cr); show(f'滾動 警報101組(含不用) {cr}',q); print('   選中:',[(y,mult[k][0]) for y,k in zip(range(2006,2027),p) if y==2006 or k!=p[y-2007]])
    J=np.concatenate([cur[:,[b]]*M for b in range(18)],1); rJ,_=vec.vsim(R,N,sus,J,mode)
    for cr in('mar','ann'): show(f'滾動 18x101 {cr}',wf(rJ,cr)[0])
    if mode=='open1':
        u=vec.st(rC[yr>=2006]); t=pd.DataFrame([(g[0],g[1],ct,u['ann'][i+1],u['mdd'][i+1]) for i,(g,ct) in enumerate(itertools.product(G,CUT))],columns=['k','w','cut','ann','mdd'])
        for ct in CUT: q=t[t.cut==ct]; print('cut',ct,'年化 min/med/max',q.ann.min().round(2),q.ann.median().round(2),q.ann.max().round(2),'勝現行組數',(q.ann>u['ann'][0]).sum(),'/25 回落med',q.mdd.median().round(2),'回落較淺組數',(q.mdd>u['mdd'][0]).sum())
        print(t[t.cut==.5].pivot(index='k',columns='w',values='ann').round(2)); print(t[t.cut==.5].pivot(index='k',columns='w',values='mdd').round(2))
        vt=np.column_stack([np.where(V6>=v,ct,1.)[i0:]*s['e0'][i0:] for v in range(1,7) for ct in(0,.25,.5,.75)]); u=vec.st(vec.vsim(R,N,sus,vt)[0][yr>=2006]); print('票數x倍數 年化\n',pd.DataFrame(u['ann'].reshape(6,4),range(1,7),CUT).round(2)); print('回落\n',pd.DataFrame(u['mdd'].reshape(6,4),range(1,7),CUT).round(2))
