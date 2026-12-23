import sys
import numpy as np, pandas as pd
from research_index.r7 import sig
from research_index.r7.core import load
from research_index.r8.eng8 import boot_p, etf_w, run8, show
D = load(); d = D.date[D.start:]; m = d >= "2006"
p = pd.read_csv(sys.argv[1] + "/put_call_ratio_official.csv.gz").set_index("date").pc_oi_pct.reindex(D.date)
z = ((p - p.rolling(120).mean()) / p.rolling(120).std()).to_numpy()
E = sig.baseline(D.c); b = sig.b_state(D.c)
R0 = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(E), D.start)[0]
A = np.where(b & (z < -1), E * .5, E); B = np.where(~b & (z > 1), .5, E); C = np.where(~b & (z > 1), .5, A)
for nm, e in (("N7a", A), ("N7b", B), ("N7c", C)):
    r, t = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(e), D.start); bp = boot_p(r[m], R0[m])
    print(nm, show(r, d, t), "差", round(bp[0], 2), "p", round(bp[3], 3), [round(show(r, d, None, a, q)["cagr"] - show(R0, d, None, a, q)["cagr"], 2) for a, q in (("2006", "2013"), ("2013", "2020"), ("2020", "2027"))])
