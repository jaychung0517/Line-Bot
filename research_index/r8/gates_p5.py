"""P5（只在 1 倍曝險時賣價外買權）G4～G9。"""
import sys
sys.argv = [sys.argv[0], "/dev/null", "1", "1", "/mnt/project-files/index-r8/data/txo"]
from research_index.r8.gates import *       # noqa
cond = (E > 0) & (E < 1.01)
M2 = O.Market(D, O.futures_frame(os.environ["IDX_RAW"]), 1., spread=2., real=real)
P = {(m_, q): mk(cond, [(m_, "C", -1., q)], 0) for m_ in (1.03, 1.04, 1.05, 1.06, 1.08) for q in (6, 20, 40)}


def lin(nm, r, r0=R0):
    s = show(r, d); bp = boot_p(r[m], r0[m], n=5000); x = pd.Series(np.log1p(r[m]) - np.log1p(r0[m])); y = len(x) / 252
    g = x.groupby((cond[D.start:][m] != np.r_[False, cond[D.start:][m][:-1]]).cumsum()).sum(); gy = x.groupby(pd.Series(d[m]).str[:4]).sum()
    f = lambda z: round((np.exp((np.log1p(r[m]).sum() - z) / y) - 1) * 100, 2)
    seg = [round(show(r, d, None, a, q)["cagr"] - show(r0, d, None, a, q)["cagr"], 2) for a, q in (("2006", "2013"), ("2013", "2020"), ("2020", "2027"))]
    print(nm, s, "p", round(bp[3], 3), "區間", round(bp[1], 2), round(bp[2], 2), seg, "去3段", f(g.nlargest(3).sum()), "較好年", (gy > 0).sum(), len(gy))


if __name__ == "__main__":
    for k, v in P.items(): lin(str(k), O.simulate(M, E, v, D.start)[0])
    lin("P5 價差×2", O.simulate(M2, E, P[1.05, 20], D.start)[0])
