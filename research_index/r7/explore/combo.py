from lab import *; from g1 import shock
SH={(k,w):shock(k,w) for k in (2,2.5,3) for w in (60,120)}
Sens=np.mean(list(SH.values()),axis=0)
XT={(f,s):ema(c,f)>ema(c,s) for f in (10,20,30) for s in (100,120,150)}
@nb.njit(cache=True)
def lazy(e,th):
    o=np.empty(len(e)); cur=e[0]
    for i in range(len(e)):
        if abs(e[i]-cur)>=th-1e-9 or (e[i]==0 and cur!=0) : cur=e[i]
        o[i]=cur
    return o
def Tens(**k): return np.mean([assemble(bB|x,**k) for x in XT.values()],axis=0)
Tmaj=np.mean(list(XT.values()),axis=0)>=.5
vk=dict(volx=np.fmax(vol20,rvol(c,60)))
if __name__=='__main__':
    for fill in ('close1','open1','close0'):
        L=Lab('combo_'+fill)
        A=lambda l,e: L.add(l,e,fill)
        A('base',base); A('S ens',lazy(base*(1-Sens),.2)); A('S majority',np.where(Sens>=.5,0,base)); A('S any',np.where(Sens>0,0,base)); A('S half',np.where(Sens>=.5,base*.5,base))
        A('T ens',lazy(Tens(),.2)); A('T maj',assemble(bB|Tmaj)); A('T maj, <=1x when only T',np.where(bB,base,np.where(Tmaj,1.,0)))
        A('T ens+S ens',lazy(Tens()*(1-Sens),.2)); A('T maj+S maj',np.where(Sens>=.5,0,assemble(bB|Tmaj))); A('T maj1x+S maj',np.where(Sens>=.5,0,np.where(bB,base,np.where(Tmaj,1.,0))))
        for (k,w),s in SH.items(): A(f'T maj + S k{k} w{w}',np.where(s,0,assemble(bB|Tmaj)))
        for (f_,s_),x in XT.items(): A(f'x{f_}/{s_} + S maj',np.where(Sens>=.5,0,assemble(bB|x)))
        A('no I: S maj',np.where((Sens<.5)&bB,np.where(bot,2.,1.),0)); A('no I: T+S maj',np.where((Sens<.5)&(bB|Tmaj),np.where(bot,2.,1.),0))
        L.show(); L.save()
