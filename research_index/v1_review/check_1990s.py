import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from prep import *; import eng
t=json.load(open(S+'/raw/twse90.json')); q=pd.Series(t).sort_index(); m=fm('TaiwanStockPrice_TAIEX').set_index('date').close; ov=q.index.intersection(m.index); print('重疊',len(ov),'最大差',(q[ov]-m[ov]).abs().max()); q=q[q.index<'1999-01-01']; print(len(q),q.index[0],q.index[-1],'每年天數',q.groupby(q.index.str[:4]).size().to_dict(),'max|r|',q.pct_change().abs().max())
yq,_=yh('TWII'); j=yq.set_index('date').close; o=q.index.intersection(j.index); print('與Yahoo重疊',len(o),'差>1點',((q[o]-j[o]).abs()>1).sum())
c=q.values; ret=q.pct_change().fillna(0).values; s=mysig.signals(c.tolist()); d=q.index.values; al=s['alarm']&s['b']
print('警報&持有段',[(d[a],d[b-1],b-a,s['e0'][a].round(2)) for a,b in segs(al)])
for dv,tax,lab in((.02,.001,'ETF成本'),):
    R=np.column_stack([ret+dv/252-.0043/252,2*(ret+dv/252)-.02/252]); N=R*0; E=np.column_stack([s['e0'],s['e1'],np.ones(len(c))]); sus=np.zeros(len(c),bool)
    for mode in('close1','close0'):
        for a in('1991-01-01',):
            z=d>=a; r,_=vec.vsim(R,N,sus,E,mode); print(lab,mode,a,'(現行,V1,買進持有)',{k:v.round(2) for k,v in vec.st(r[z]).items()}); y=pd.DataFrame(r[z]).groupby(np.array([w[:4] for w in d[z]])).apply(lambda g:((1+g).prod()-1)*100).round(1); print(y.T.to_string())
    E2=[s['e0']]
    for a,b in segs(al): e=s['e0'].copy(); e[a:b]*=.5; E2.append(e)
    r,_=vec.vsim(R,N,sus,np.column_stack(E2),'close1'); L=np.log1p(r).sum(0); print('各段貢獻%',((L[1:]-L[0])*100).round(2),'和',((L[1:]-L[0])*100).sum().round(2))
