from ov import *
o=overlay(tomw(1,3),bB&~Sm,1.); y=np.array([int(d[:4]) for d in dt])
mk=pd.Series(dt).str[:7]
# 每個視窗（跨月）合併：以月初那個月編號
wid=np.where(rev[S:]<1,1,0)+pd.Series(dt).str[:4].astype(int).to_numpy()*12+pd.Series(dt).str[5:7].astype(int).to_numpy()
act=o!=0; g=pd.Series(o[act]).groupby(wid[act]).sum(); yy=(g.index-1)//12
for a,b in ((2000,2005),(2006,2010),(2011,2015),(2016,2020),(2021,2026),(2010,2026),(2006,2026)):
    q=g[(yy>=a)&(yy<=b)]; print(a,b,'次數',len(q),'每次平均%',(q.mean()*100).round(2),'勝率',(q>0).mean().round(2),'t',(q.mean()/q.std()*np.sqrt(len(q))).round(2),'PF',(q[q>0].sum()/-q[q<0].sum()).round(2),'最差%',(q.min()*100).round(1))
# 對照：隨機 4 日視窗
rng=np.random.default_rng(0); tot=[]
for off in range(0,20):
    w=(pos>=off)&(pos<off+4); oo=overlay(w,bB&~Sm,1.); tot.append((off,(oo[I].sum()*100/21).round(2)))
print('各起始日的 4 日視窗，年均貢獻%',tot, 'TOM',(o[I].sum()*100/21).round(2))
