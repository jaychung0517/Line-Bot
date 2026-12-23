from lab import *
rr=np.r_[0,c[1:]/c[:-1]-1]
@nb.njit(cache=True)
def shock_state(sh,c,lo,hi):
    n=len(c); o=np.zeros(n,nb.boolean); cur=False
    for i in range(n):
        if sh[i] and c[i]<lo[i]: cur=True
        elif cur and c[i]>hi[i]: cur=False
        o[i]=cur
    return o
def shock(k=2.,w=60,ex=20,re=20):
    sd=pd.Series(rr).rolling(w).std().shift(1).to_numpy(); return shock_state(rr<-k*sd,c,ema(c,ex),ema(c,re))
if __name__=='__main__':
    L=Lab('g1_shock'); L.add('base',base)
    for k in (1.5,1.75,2,2.25,2.5,2.75,3,3.5):
        for w in (20,60,120):
            for ex,re in ((20,20),(20,10),(10,10),(30,30)):
                L.add(f'k{k} w{w} ex{ex} re{re}',np.where(shock(k,w,ex,re),0,base))
    d=pd.DataFrame(L.rows).iloc[1:]; sp=d.v.str.extract(r'k(\S+) w(\S+) ex(\S+)'); d['k'],d['w'],d['ex']=sp[0],sp[1],d.v.str.split(' ',n=2).str[2]
    for m_ in ('cagr','mdd','mar','mar_all','pf_m'): print(m_); print(d.pivot_table(index='k',columns=['w','ex'],values=m_).round(2).to_string())
    L.wf(); L.save()
    L=Lab('g2_trendor'); L.add('base',base); sc=pd.Series(c)
    for f_ in (5,10,20,30,50):
        for s_ in (80,100,120,150,200): L.add(f'x{f_}/{s_}|B',assemble(bB|(ema(c,f_)>ema(c,s_))))
    for k in (60,90,120,150,180,200,250): L.add(f'mom{k}|B',assemble(bB|(np.nan_to_num(c/sc.shift(k).to_numpy()-1,nan=1)>0)))
    L.show(); L.wf(); L.save()
