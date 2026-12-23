import glob, json, sys
import numpy as np, pandas as pd
from research_index.r7.core import load
from research_index.r8.oos import row, test
from research_index.r7 import sig
rs = {}
for f in glob.glob(sys.argv[1] + "/*.json"):
    j = json.load(open(f)).get("data", [])
    if not j: continue
    x = pd.DataFrame(j).drop_duplicates("date").set_index("date").sort_index(); x = x[x.close > 0]
    r = x.spread / (x.close - x.spread); rs[f[-9:-5]] = r.where(r.abs() < .075)
X = pd.DataFrame(rs).sort_index(); X = X[X.notna().sum(axis=1) >= 10]; r = X.mean(axis=1)
D = load(); t = pd.Series(D.c, index=D.date).pct_change(); j = r.index.intersection(t.index)
print("檔數", X.shape[1], X.notna().sum(axis=1).groupby(X.index.str[:4]).median().to_dict(), "天", len(r), r.index[0], "1999 相關", np.corrcoef(r[j][1:], t[j][1:])[0, 1], "波動比", r[j].std() / t[j].std())
print("每年%", ((1 + r).groupby(r.index.str[:4]).prod() - 1).mul(100).round(1).to_dict())
r = r[r.index < "1999"]; c = 1000 * np.cumprod(1 + r.to_numpy()); d = r.index.to_numpy(str)
T = [row(f"合成 1993–1998 k={k}", test(d, c, "1993", 0.02, k)) for k in (1., 1.2)]
print(pd.DataFrame(T).T.to_string())
o, dd, h = test(d, c, "1993", .02)
for k, v in o.items(): print(k, pd.Series(np.log1p(v)).groupby(pd.Series(dd).str[:4]).sum().pipe(np.expm1).mul(100).round(1).to_dict())
