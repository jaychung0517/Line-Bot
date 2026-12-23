"""P3（T 收盤成交）、P4（I 上限 2）、P5（1 倍時賣價外 5% 買權）樣本外。用法：oosrun2.py intl資料夾 tw資料夾"""
import glob, json, os, sys
from math import log
from pathlib import Path
import numpy as np, pandas as pd
from research_index.r7 import sig
from research_index.r7.core import _us
from research_index.r8.eng8 import etf_w, run8, stats
from research_index.r8.optsim import black
P, us = Path(sys.argv[1]), Path(os.environ["IDX_US"])


def rd(f, adj):
    d = pd.DataFrame(json.loads(f.read_text())["data"]).drop_duplicates("date").sort_values("date").set_index("date")
    d = d[(d.Close > 0) & (d.index <= "2026-12-22")]
    k = d.Adj_Close / d.Close if adj else 1.
    return d.Close * k, d.Open * k


def shortcall(d, c, cond, vix, k=1.0, m=1.05, days=28):
    s = pd.Series(np.diff(np.log(c), prepend=np.log(c[0])))
    a = (.016 + .49 * s.rolling(20).std() * 252 ** .5 + .49 * s.rolling(60).std() * 252 ** .5).to_numpy() * k
    if vix is not None: a = np.where(np.isfinite(vix), vix / 100, a)
    iv = lambda t, K, T: min(max(a[t] + (-.55 * a[t] * (x := log(K / c[t]) / max(T, 5 / 365) ** .5) + .19 * .16 / a[t] * x * x), .5 * a[t]), 2.5 * a[t])
    D = pd.to_datetime(d).to_numpy().astype("datetime64[D]").astype(int); o = np.zeros(len(c)); on = False
    for t in range(61, len(c)):
        if on:
            T = max(ex - D[t], 0) / 365; p = black(c[t], K, T, iv(t, K, T), "C"); o[t] -= q * (p - p0); p0 = p
            if not cond[t] or T <= 0: o[t] -= q * p * .02 * (T > 0); on = False
        if cond[t] and not on:
            K, ex = c[t] * m, D[t] + days; p0 = black(c[t], K, days / 365, iv(t, K, days / 365), "C"); q = 1 / c[t]; o[t] -= q * p0 * .02; on = True
    return o


def go(name, d, c, op, dv, vix, a):
    r = np.r_[0, c[1:] / c[:-1] - 1]; on = np.nan_to_num(np.r_[0, op[1:] / c[:-1] - 1]); ok = float((np.abs(on) < 1e-6).mean())
    X = lambda v: np.column_stack([v, 2 * v])
    Rt = np.column_stack([r + dv / 252 - .0043 / 252, 2 * (r + dv / 252) - .02 / 252]); Rn = X(on); Rd = (1 + Rt) / (1 + Rn) - 1
    rc = np.full(len(c), .01 / 252); E = sig.baseline(c); E2 = sig.baseline(c, cap=2.); m = np.arange(len(c)) >= a if isinstance(a, int) else d >= a
    f = lambda e, z: run8(Rn, Rd, rc, etf_w(e), 0, z)[0]
    b1, b0, bc = f(E, "open1"), f(E, "close0"), f(E, "close1")
    o = shortcall(d, c, (E > 0) & (E < 1.01), vix)
    q = {k: stats(v[m], d[m]) for k, v in dict(o1=b1, c0=b0, c1=bc, p4=f(E2, "open1"), p5=bc + o).items()}
    z = lambda x, y, k: round(q[x][k] - q[y][k], 2)
    return {"市場": name, "開盤=前收": round(ok, 2), "現行(開盤)": round(q["o1"]["cagr"], 2), "P3差": z("c0", "o1", "cagr"), "P3回落差": z("c0", "o1", "mdd"),
            "P4差": z("p4", "o1", "cagr"), "P4回落差": z("p4", "o1", "mdd"), "P5差": z("p5", "c1", "cagr"), "P5回落差": z("p5", "c1", "mdd")}


vix = _us(us, "^VIX", "Close"); rows = []
for k, f, dv, mu in (("S&P500", us / "USStockPrice_^GSPC.json", .02, 1.), ("那斯達克", P / "%5EIXIC.json", .008, 1.15), ("道瓊", P / "%5EDJI.json", .022, 1.)):
    c, o = rd(f, False); rows.append(go(k, c.index.to_numpy(str), c.to_numpy(float), o.to_numpy(float), dv, vix.reindex(c.index).to_numpy() * mu, 252))
for f in sorted(P.glob("EW*.json")):
    c, o = rd(f, True); rows.append(go(f.stem, c.index.to_numpy(str), c.to_numpy(float), o.to_numpy(float), 0., None, 252))
T = pd.DataFrame(rows).set_index("市場"); pd.set_option("display.width", 220); print(T.to_string())
g = [x for x in T if "差" in x]; print(pd.DataFrame({"平均": T[g].mean().round(2), "較好": (T[g] > 0).sum(), "個數": len(T)}).to_string())
u = T[T["開盤=前收"] < .1]; print("開盤可信的市場", len(u), "P3 平均", u["P3差"].mean().round(2), (u["P3差"] > 0).sum())
rs = {}
for f in glob.glob(sys.argv[2] + "/*.json"):
    j = json.load(open(f)).get("data", [])
    if j:
        x = pd.DataFrame(j).drop_duplicates("date").set_index("date").sort_index(); x = x[(x.close > 0) & (x.open > 0)]; ref = x.close - x.spread
        r = x.spread / ref; rs[f] = pd.DataFrame({"r": r.where(r.abs() < .075), "o": (x.open / ref - 1).where(r.abs() < .075)})
R = pd.concat({k: v.r for k, v in rs.items()}, axis=1).sort_index(); O = pd.concat({k: v.o for k, v in rs.items()}, axis=1).sort_index()
k = R.notna().sum(axis=1) >= 10; r, on = R[k].mean(axis=1), O[k].mean(axis=1); r, on = r[r.index < "1999"], on[on.index < "1999"]
c = 1000 * np.cumprod(1 + r.to_numpy()); op = np.r_[c[0], c[:-1]] * (1 + on.to_numpy())
print(pd.DataFrame([go("合成台股93–98", r.index.to_numpy(str), c, op, .02, None, "1993")]).to_string())
