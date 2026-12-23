import sys,io,pandas as pd,numpy as np
y=sys.argv[1]
p=f"{sys.argv[2]}/data_TXFR1_{y}.sql"
rows=[]
with open(p,encoding='utf-8',errors='replace') as f:
    for l in f:
        if l[:3]=='20'+y[2] : rows.append(l)
d=pd.read_csv(io.StringIO(''.join(rows)),sep='\t',header=None,names=['dt','p','o','h','l','c','v','td','syn'])
hm=d.dt.str[11:16]; d['hm']=hm
day=d[(hm>='08:45')&(hm<='13:44')]; ng=d[(hm>='15:00')|(hm<'05:01')]
def last_before(g,t):
    x=g[g.hm<=t]; return x.c.iloc[-1] if len(x) else np.nan
g=day.groupby('td')
out=pd.DataFrame({'o0845':g.o.first(),'h':g.h.max(),'l':g.l.min(),'c1344':g.c.last(),'v':g.v.sum()})
for t in ('09:00','09:30','13:24','13:29'):
    x=day[day.hm<=t].groupby('td').c.last(); out['c'+t.replace(':','')]=x
r=np.log(day.c)-np.log(day.o); day=day.assign(r5=np.log(day.c))
day=day[day.hm.str[-1].isin(['4','9'])]
rr=day.groupby('td').r5.diff(); out['rv_day']=(rr**2).groupby(day.td).sum()
gn=ng.groupby('td'); out['n_o']=gn.o.first(); out['n_c']=gn.c.last(); out['n_h']=gn.h.max(); out['n_l']=gn.l.min()
out.to_pickle(f'{sys.argv[3]}/tx_{y}.pkl')
