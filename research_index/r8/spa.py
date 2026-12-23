"""第八輪全部候選的嘗試次數校正（White Reality Check／studentized SPA，21 日循環區塊），2006 年起，對現行版的對數報酬差。"""
import sys
import numpy as np, pandas as pd
R = {}
for f in sys.argv[1:]:
    R.update({f"{f[-14:]}|{k}": v for k, v in pd.read_pickle(f).items()})
from research_index.r7.core import load
D = load(); d = D.date[D.start:]; m = d >= "2006"
b0 = next(v for k, v in R.items() if k.endswith("|現行"))
K = [k for k in R if not k.endswith("|現行")]
X = np.column_stack([np.log1p(np.maximum(R[k][m], -.99)) - np.log1p(b0[m]) for k in K])
N = len(X); mu = X.mean(0); g = np.random.default_rng(3); B = 2000; L = 21
n = int(np.ceil(N / L)); cs = np.vstack([np.zeros(X.shape[1]), np.cumsum(np.vstack([X, X[:L + 1]]), 0)])
M = np.empty((B, X.shape[1]))
for i in range(B):
    s = g.integers(0, N, n); M[i] = (cs[s + L] - cs[s]).sum(0) / (n * L)
sd = M.std(0); t = mu / sd
rc = ((M - mu).max(1) >= mu.max()).mean()
spa = (((M - np.where(t > -np.sqrt(2 * np.log(np.log(N))), mu, 0)) / sd).max(1) >= t.max()).mean()
print("組數", len(K), "RC p", rc, "SPA p", spa, "最高 t", t.max(), K[int(t.argmax())])
for k in K:
    if "預算" in k and "現行＋" in k or "平價 " in k and "現行＋" in k:
        i = K.index(k); q = (((M - mu) / sd).max(1) >= t[i]).mean(); print(k.split("|")[1], "單獨 t", round(t[i], 2), "校正本輪 p", round(q, 3))
