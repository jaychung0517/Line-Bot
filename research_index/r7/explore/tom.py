from lab import *
ym=pd.Series(D.date).str[:7]; pos=ym.groupby(ym).cumcount().to_numpy(); rev=ym.groupby(ym).cumcount(ascending=False).to_numpy()
r=np.r_[0,c[1:]/c[:-1]-1]   # 當日報酬
rt=D.Ron[:,4]; tot=(1+D.Ron[:,0])*(1+D.Rid[:,0])-1
prev=np.r_[True,bB[:-1]]; m=np.arange(n)>=S
print('當日報酬 bp（前一日收盤 B 持有）；pos=月初第幾日 rev=月底倒數')
for nm,key,ks in (('倒數',rev,range(9,-1,-1)),('月初',pos,range(0,12))):
    for k in ks:
        q=m&(key==k); a=q&prev; b=q&~prev
        g=[tot[a&(D.date>=x)&(D.date<y)].mean()*1e4 for x,y in (('2000','2006'),('2006','2013'),('2013','2020'),('2020','2027'))]
        print(nm,k+1,f'in {tot[a].mean()*1e4:6.1f} t={tot[a].mean()/tot[a].std()*np.sqrt(a.sum()):4.1f} n={a.sum()} | out {tot[b].mean()*1e4:6.1f} | 分期',np.round(g,0))
