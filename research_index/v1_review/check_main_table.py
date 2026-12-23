import sys; sys.path.insert(0,__import__('os').path.dirname(__file__))
from mydata import *; import mysig,eng
x=load()
for k,sid in(('5','T0050'),('2','T631')):
    y,_=yh(sid); m=x[['date','N'+k,'R'+k]].merge(y,on='date'); m['yN']=m.open/m.close.shift()-1; m['d']=(m.yN-m['N'+k]).abs()
    q=m[(m.d>.02)&(m.date>'2009-06')]; print(sid,'open mismatch>2%',len(q)); print(q[['date','N'+k,'yN','R'+k]].head(30).to_string())
f=fm('TaiwanStockPrice_00631L'); print(f[f.date.between('2015-01-20','2015-01-27')][['date','open','max','min','close']].to_string())
f=fm('TaiwanStockPrice_00631L'); b=f[(f.open>f['max']+1e-9)|(f.open<f['min']-1e-9)|(f.close>f['max'])|(f.close<f['min'])]; print('OHLC bad',len(b))
s=mysig.signals(x.close.tolist())
rows=[];Y={}
for mode in('open1','close1','close0'):
    for v,e in(('現行',s['e0']),('V1',s['e1'])):
        q=eng.sim(x,e,mode); st,y=eng.stats(q); st15,_=eng.stats(q,'2015-01-01'); st00,_=eng.stats(q,'2000-01-01'); rows.append(dict(mode=mode,v=v,**st,a15=st15['ann'],m15=st15['mdd'],a00=st00['ann'],m00=st00['mdd'])); Y[mode,v]=y
print(pd.DataFrame(rows).round(2).to_string()); print(pd.DataFrame({k[1]:Y[k] for k in Y if k[0]=='open1'}).round(1).T.to_string())
# 停牌期間的目標變化
for a,b in(('2025-06-09','2025-06-19'),('2026-03-20','2026-04-02')):
    i=x.date.between(a,b).values; print(list(zip(x.date[i],s['e0'][i].round(2),s['e1'][i].round(2))))
