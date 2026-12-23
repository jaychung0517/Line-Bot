from combo import *
Sm=Sens>=.5
ym=pd.Series(D.date).str[:7]; pos=ym.groupby(ym).cumcount().to_numpy(); rev=ym.groupby(ym).cumcount(ascending=False).to_numpy()
RTX=(1+D.Ron[:,4])*(1+D.Rid[:,4])-1
def overlay(w,gate,add,cost=.00014,lag=2):
    p=w&np.r_[np.zeros(lag,bool),gate[:-lag]]; p=p.astype(float)*add
    ch=np.abs(np.diff(np.r_[0,p,0])); return (p*RTX-(ch[:-1]+ch[1:])*0-ch[:-1]*cost-np.where(np.r_[p[1:],0]<p,(p-np.r_[p[1:],0])*cost,0)*0 - 0)[S:] - np.r_[0,np.maximum(p[:-1]-p[1:],0)][S:]*0
def tomw(a,b): return (rev<a)|(pos<b)
if __name__=='__main__':
    cores={'現行':base,'S半':np.where(Sm,base*.5,base),'S全':np.where(Sm,0,base),'B+底':np.where(bB,np.where(bot,2.,1.),0),'B+底+S全':np.where(~Sm&bB,np.where(bot,2.,1.),0),'B+底+S半':np.where(bB,np.where(bot,2.,1.),0)*np.where(Sm,.5,1)}
    for fill in ('close1','open1'):
        L=Lab('ov_'+fill)
        for cn,e in cores.items():
            r,t=run(D,e,fill)
            for nm,o in {'—':0,**{f'TOM(-{a},+{b})x{q}':overlay(tomw(a,b),bB&(~Sm),q) for a,b in ((1,3),(1,4),(0,5)) for q in (.5,1.)}}.items():
                x=r+o; st=stats(x[I],dt[I]); f=stats(x,dt); L.rows.append({'v':cn+' '+nm,**st,'pf_t':np.nan,'tpy':(t[I]>.02).sum()/21,'cagr_all':f['cagr'],'mdd_all':f['mdd'],'mar_all':f['mar']}); L.R.append(x); L.lab.append(cn+nm)
            for k in (1.25,1.5):
                L.add(f'{cn} 全體×{k}(期貨補)',weights(e*k),fill)
            L.add(f'{cn} 底2.5x',weights(np.where(e>=2,2.5,e)),fill); L.add(f'{cn} 底3x',weights(np.where(e>=2,3.,e)),fill)
        L.show(); L.save()
