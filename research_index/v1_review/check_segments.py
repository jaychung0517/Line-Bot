import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from prep import *
x,s,i0,d,R,N,sus=get(); e0=s['e0'][i0:]; al=(s['alarm']&s['b'])[i0:]; z=d>='2006'; n=len(d)
allseg=segs(al); sg=[q for q in allseg if d[q[0]]>='2006']; print(len(allseg),len(sg))
def E_of(keep,base=e0):
    e=base.copy()
    for a,b in keep: e[a:b]*=.5
    return e
# 單段貢獻
E=np.column_stack([e0]+[E_of([q]) for q in sg]+[E_of(sg)]); r,_=vec.vsim(R,N,sus,E); L=np.log1p(r[z]).sum(0); g=(L[1:-1]-L[0])*100
T=pd.DataFrame({'start':[d[a] for a,b in sg],'end':[d[b-1] for a,b in sg],'days':[b-a for a,b in sg],'E0':[e0[a] for a,b in sg],'eff%':g}).round(2)
T.to_csv(S+'/segs.csv',index=False); print(T.to_string()); print('win',(g>0).sum(),'sum',g.sum(),'total',(L[-1]-L[0])*100,'median',np.median(g),'mean',g.mean(),'t',g.mean()/(g.std(ddof=1)/len(g)**.5))
o=np.argsort(-g); rows=[]
for k in (0,1,2,3,5,8):
    top=[q for i,q in enumerate(sg) if i not in o[:k]]; bot=[q for i,q in enumerate(sg) if k==0 or i not in o[-k:]]
    r,_=vec.vsim(R,N,sus,np.column_stack([E_of(top),E_of(bot)])); u=vec.st(r[z]); rows.append((k,*u['ann'].round(2),*u['mdd'].round(2)))
print(pd.DataFrame(rows,columns=['拿掉k段','去最好 年化','去最差 年化','去最好 回落','去最差 回落']).to_string()); 
# 2000-2005 段
pre=[q for q in allseg if d[q[0]]<'2006']; r,_=vec.vsim(R,N,sus,np.column_stack([e0]+[E_of([q]) for q in pre])); y=d<'2006'; L=np.log1p(r[y]).sum(0); g2=(L[1:]-L[0])*100; print('2000-05 segs',[(d[a],d[b-1],round(v,2)) for (a,b),v in zip(pre,g2)],'sum',g2.sum(),'win',(g2>0).sum())
# 機制：警報&持有 T 日收盤 → T+1 開盤 ~ T+2 開盤 的報酬（0050）
oo=(1+R[:,0])/(1+N[:,0])*np.r_[1+N[1:,0],1]-1; f=np.r_[oo[1:],np.nan]
h=s['b'][i0:]; below=x.close.values[i0:]<pd.Series(x.close).ewm(span=20,adjust=False).mean().values[i0:]
for a,b in(('2000','2006'),('2006','2015'),('2015','2099'),('2006','2099')):
    p=(d>=a)&(d<b)
    for nm,m in(('警報&持有',al&p),('持有非警報',h&~al&p),('持有非警報&<EMA20',h&~al&below&p)):
        q=f[m]; q=q[np.isfinite(q)]; print(a,b,nm,len(q),'日均bp',round(q.mean()*1e4,1),'sd%',round(q.std()*100,2),'t',round(q.mean()/q.std()*len(q)**.5,2),'勝率',round((q>0).mean(),2))
