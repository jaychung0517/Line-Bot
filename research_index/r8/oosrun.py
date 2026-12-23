import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd
from research_index.r7.core import _us
from research_index.r8.oos import row, test
from research_index.r8.eng8 import stats
P = Path(sys.argv[1]); us = Path(os.environ["IDX_US"])


def rd(f, col):
    d = pd.DataFrame(json.loads(f.read_text())["data"]).drop_duplicates("date").sort_values("date")
    s = d.set_index("date")[col].astype(float)
    return s[(s > 0) & (s.index <= "2026-12-22")]


vix = _us(us, "^VIX", "Close")
S = {"S&P500": (rd(us / "USStockPrice_^GSPC.json", "Close"), .02), "那斯達克": (rd(P / "%5EIXIC.json", "Close"), .008), "道瓊": (rd(P / "%5EDJI.json", "Close"), .022)}
nm = dict(EWA="澳洲", EWC="加拿大", EWD="瑞典", EWG="德國", EWH="香港", EWI="義大利", EWJ="日本", EWK="比利時", EWL="瑞士", EWM="馬來西亞", EWN="荷蘭",
          EWO="奧地利", EWP="西班牙", EWQ="法國", EWS="新加坡", EWU="英國", EWW="墨西哥", EWY="韓國", EWZ="巴西")
for k, v in nm.items():
    S[v] = (rd(P / f"{k}.json", "Adj_Close"), 0.)
rows, per = [], {}
for k, (s, dv) in S.items():
    d, c = s.index.to_numpy(str), s.to_numpy()
    vx = vix.reindex(s.index).to_numpy() * (1.15 if k == "那斯達克" else 1.) if k in ("S&P500", "那斯達克", "道瓊") else None
    a = test(d, c, 252, dv, 1., vx)
    rows.append(row(k, a)); per[k] = a
    r2 = row(k, test(d, c, 252, dv, 1.2 if vx is None else 1.1, vx))
    rows[-1]["1% 保守"] = r2["買權1% 差"]; rows[-1]["2% 保守"] = r2["買權2% 差"]
T = pd.DataFrame(rows).set_index("市場"); pd.set_option("display.width", 250)
print(T.to_string()); q = [c for c in T if "差" in c or "保守" in c]
print(T[q].mean().round(2).to_string()); print("較好個數 / %d" % len(T)); print((T[q] > 0).sum().to_string())
X = pd.concat([pd.Series(np.log1p(o["買權1%"]) - np.log1p(o["現行"]), index=dd) for o, dd, _ in per.values()], axis=1).sort_index()
z = X.mean(axis=1); print("等權 年化對數差", z.mean() * 25200, "t", z.mean() / z.std() * len(z) ** .5)
X = pd.concat([pd.Series(np.log1p(o["線性0.5倍"]) - np.log1p(o["現行"]), index=dd) for o, dd, _ in per.values()], axis=1).sort_index(); z = X.mean(axis=1)
print("線性 等權", z.mean() * 25200, "t", z.mean() / z.std() * len(z) ** .5)
for a, b in (("1990", "2000"), ("2000", "2010"), ("2010", "2020"), ("2020", "2027")):
    y = z[(z.index >= a) & (z.index < b)]; print(a, round(y.mean() * 25200, 2))
T.to_csv("/home/user/r8/oos.csv")
