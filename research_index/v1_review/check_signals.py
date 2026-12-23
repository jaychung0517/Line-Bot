import sys,json,re; sys.path.insert(0,__import__('os').path.dirname(__file__))
import numpy as np,pandas as pd, mysig
S=__import__('os').environ['V1R_DATA']
t=pd.DataFrame(json.load(open(S+'/raw/TaiwanStockPrice_TAIEX.json'))['data']); print('bad rows',(t.close<=0).sum(),t.date.duplicated().sum(), t.date.is_monotonic_increasing)
t=t[t.close>0]; t=t[t.date<='2026-12-01'].reset_index(drop=True); print(len(t),t.date.iloc[0])
s=mysig.signals(t.close.tolist()); d=t.date.values
md=open(sys.argv[1]).read(); code=re.search(r"```python\n(.*?)```",md,re.S).group(1); ns={}; exec(code,ns)
e,a=ns['v1_exposure'](t.close.values); df=np.abs(e-s['e1']); print('diff vs ref exposure',np.nanmax(df),d[df>1e-9][:20],(a!=s['alarm']).sum())
m=(d>='2006-01-01'); print('days',m.sum(),'alarm',(s['alarm']&m).sum(),'alarm&B',(s['alarm']&s['b']&m).sum())
x=s['alarm']&s['b']&m; seg=[]; 
for i in range(len(x)):
    if x[i] and not x[i-1]: j=i
    if x[i] and (i+1==len(x) or not x[i+1]): seg.append(f"{d[j]}~{d[i]}({i-j+1})")
exp=re.search(r"\n(2006-01-18~.*)\n",md).group(1).split('; '); print(len(seg),'segments; match',seg==exp, set(seg)^set(exp))
for q in ['2007-07-27','2020-03-12','2024-08-05','2025-06-02','2026-07-17','2026-12-01']:
    i=list(d).index(q); print(q,t.close[i],{k:(round(float(v[i]),4)) for k,v in s.items()})
