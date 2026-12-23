from combo import *
Sm=Sens>=.5
for fill in ('close1','open1'):
    rb,_=run(D,base,fill); rs,_=run(D,np.where(Sm,0,base),fill)
    d=np.log1p(rs)-np.log1p(rb); act=(Sm&(base>0))[S:]; 
    # 事件：S 有作用的連續區間（多給 3 日尾巴）
    ev=[];i0=0
    lab=np.zeros(len(act),int); k=0; last=-99
    for i in range(len(act)):
        if act[i]:
            if i-last>10: k+=1
            last=i
        if k and i-last<=10: lab[i]=k
    g=pd.DataFrame({'d':dt,'x':d*100,'lab':lab,'a':act}).query('lab>0').groupby('lab').agg(a=('d','first'),z=('d','last'),n=('a','sum'),gain=('x','sum'))
    print(fill,'事件數',len(g),'勝率',(g.gain>0).mean().round(2),'合計%',g.gain.sum().round(1),'2006後',g[g.a>='2006'].gain.sum().round(1),'前5大',g.gain.nlargest(5).round(1).tolist(),'最差5',g.gain.nsmallest(5).round(1).tolist())
    if fill=='open1': print(g.round(2).to_string())
def boot(ra,rb,B=2000,L=60,seed=1):
    rng=np.random.default_rng(seed); m=len(ra); nb_=int(np.ceil(m/L)); out=[]
    la,lb=np.log1p(ra),np.log1p(rb)
    for _ in range(B):
        ix=(rng.integers(0,m,nb_)[:,None]+np.arange(L))%m; ix=ix.ravel()[:m]
        a,b=la[ix],lb[ix]; ca,cb=np.cumsum(a),np.cumsum(b)
        f=lambda q: np.expm1((q-np.maximum.accumulate(np.maximum(q,0))).min())
        out.append((np.expm1(ca[-1]*252/m)-np.expm1(cb[-1]*252/m),f(ca)-f(cb)))
    return np.array(out)
if __name__=='__main__':
    for fill in FILL:
        rb,_=run(D,base,fill)
        for nm,e in (('S maj',np.where(Sm,0,base)),('S half',np.where(Sm,base*.5,base)),('noI+S',np.where(~Sm&bB,np.where(bot,2.,1.),0)),('T maj',assemble(bB|Tmaj))):
            ra,_=run(D,e,fill); o=boot(ra[I],rb[I]); print(fill,nm,'ΔCAGR 中位',np.round(np.median(o[:,0])*100,2),'90%CI',np.round(np.quantile(o[:,0],[.05,.95])*100,2),'P(Δ>0)',(o[:,0]>0).mean().round(2),'| ΔMDD 中位',np.round(np.median(o[:,1])*100,2),'P(MDD較淺)',(o[:,1]>0).mean().round(2))
