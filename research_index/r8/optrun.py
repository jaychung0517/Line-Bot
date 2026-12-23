"""把 O1～O6 全部候選跑一遍。用法：optrun.py 輸出.csv [ivmult] [spreadmult] [real 目錄]"""
import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research_index.r7 import sig
from research_index.r7.core import load
from research_index.r7.strategies7 import tom_days
from research_index.r8 import optsim as O
from research_index.r8.eng8 import boot_p, etf_w, run8, show

out = sys.argv[1]
ivm = float(sys.argv[2]) if len(sys.argv) > 2 else 1.
spr = float(sys.argv[3]) if len(sys.argv) > 3 else 1.
D = load()
c, n = D.c, len(D.c)
d = D.date[D.start:]
real = None
if len(sys.argv) > 4:
    from research_index.r8.realpx import RealPx
    real = RealPx(sys.argv[4], D.date, D.c)
M = O.Market(D, O.futures_frame(os.environ["IDX_RAW"]), ivm, spread=spr, real=real)
E = sig.baseline(c)
b = sig.b_state(c)
bot = sig.bottom(c) & b
E1 = np.minimum(E, 1.)
one = np.ones(n)
win = tom_days(D.date)
# 持有第 t+1 日的報酬 ⇔ t 日收盤持有
hold_tom = np.r_[win[1:], False]


def r_none(t): return None, [], 0


def mk(cond, spec, roll=0, tag=1, fixed_day=None):
    def r(t):
        return (tag, spec, roll) if cond[t] else (None, [], 0)
    return r


def scaled(x, moneyness, cp, mind, roll, mult):
    """單位數隨 x[t] 變動（x 改變時重建）。"""
    def r(t):
        return (round(float(x[t]), 3), [(moneyness, cp, x[t] * mult, mind)], roll) if x[t] > 1e-9 else (None, [], 0)
    return r


C = {"現行": (E, r_none)}
# O1 月初買權（B 持有時）
for m in (.97, 1.0, 1.02):
    for u in (1., 2.):
        for mind in (6, 25):
            C[f"O1 月初買權 K{m:.0%} {u:.0f}倍名目 ≥{mind}天"] = (E, mk(hold_tom & b, [(m, "C", u, mind)]))
# O2 超過 1 倍的部分用買權
x = E - E1
for m, mult in ((.95, 1.25), (1.0, 1.0), (1.0, 2.0), (1.03, 2.0)):
    for mind, roll in ((25, 5), (75, 30)):
        C[f"O2 加碼改買權 K{m:.0%} ×{mult} {mind}天"] = (E1, scaled(x, m, "C", mind, roll, mult))
C["O2 對照：不加碼（上限1倍）"] = (E1, r_none)
# 只有底部改買權
xb = np.where(bot, np.maximum(E - 1, 0), 0)
Eb = np.where(bot, 1., E)
for m, mult in ((.95, 1.25), (1.0, 2.0)):
    C[f"O2b 只有底部改買權 K{m:.0%} ×{mult} 25天"] = (Eb, scaled(xb, m, "C", 25, 5, mult))
# O3 避險
inn = E > 0
for lab, sp in {"賣權95%": [(.95, "P", 1., 20)], "賣權90%": [(.90, "P", 1., 20)],
                "賣權價差95/85": [(.95, "P", 1., 20), (.85, "P", -1., 20)],
                "領口95/105": [(.95, "P", 1., 20), (1.05, "C", -1., 20)],
                "領口95/107": [(.95, "P", 1., 20), (1.07, "C", -1., 20)]}.items():
    C[f"O3 持股加{lab}"] = (E, mk(inn, sp, 0))
C["O3 只在I>1或底部時買賣權95%"] = (E, mk(E > 1.01, [(.95, "P", 1., 20)], 0))
C["O3 持股加賣權95%＋曝險加到1.5"] = (np.where(inn, np.maximum(E, 1.5), 0), mk(inn, [(.95, "P", 1.5, 20)], 0))
Eh = np.where(b, E, 1.)
for m in (.95, 1.0):
    C[f"O3x B出場不賣、改買賣權{m:.0%}"] = (Eh, mk(~b, [(m, "P", 1., 20)], 0))
C["O3x 買進持有＋每月賣權95%"] = (one, mk(one > 0, [(.95, "P", 1., 20)], 0))
C["O3x 買進持有＋每月賣權90%"] = (one, mk(one > 0, [(.90, "P", 1., 20)], 0))
# O4 空手買權
for m in (1.0, 1.03, 1.05):
    for u in (.5, 1.):
        C[f"O4 空手買權 K{m:.0%} {u}倍 25天"] = (E, mk(~b, [(m, "C", u, 25)], 5))
C["O4 空手買權價差100/107 1倍"] = (E, mk(~b, [(1.0, "C", 1., 25), (1.07, "C", -1., 25)], 5))
C["O4 急跌後空手才買 K102% 1倍"] = (E, mk(~b & (c < sig.ema(c, 60) * .93), [(1.02, "C", 1., 25)], 5))
# O5 收入
for m in (1.03, 1.05, 1.08):
    C[f"O5 持股賣買權{m:.0%}（備兌）"] = (E, mk(inn, [(m, "C", -1., 20)], 0))
C["O5 只在1倍時賣買權105%"] = (E, mk(inn & (E < 1.01), [(1.05, "C", -1., 20)], 0))
for m in (.95, .90):
    C[f"O5 空手賣賣權{m:.0%}"] = (E, mk(~b, [(m, "P", -1., 20)], 0))
C["O5 空手賣賣權價差95/88"] = (E, mk(~b, [(.95, "P", -1., 20), (.88, "P", 1., 20)], 0))
# O6 全部用買權代替 ETF
z = np.zeros(n)
for m, mult in ((.90, 1.), (.95, 1.), (1.0, 1.), (1.0, 1.5), (.95, 1.5)):
    for mind, roll in ((25, 5), (75, 30)):
        C[f"O6 全用買權 K{m:.0%} ×{mult} {mind}天"] = (z, scaled(E, m, "C", mind, roll, mult))
for u in (1., 1.5):
    C[f"O6 合成多單（買平價買權賣賣權）×{u}"] = (z, (lambda u: lambda t: (round(float(E[t]), 3), [(1., "C", E[t] * u, 25), (1., "P", -E[t] * u, 25)], 5) if E[t] > 0 else (None, [], 0))(u))


def one_run(k):
    e, r = C[k]
    return k, O.simulate(M, e, r, D.start)


if __name__ == "__main__":
    R0, _ = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(E), D.start, "open1")
    with Pool(4) as p:
        res = p.map(one_run, list(C), chunksize=2)
    m = d >= "2006"
    rows = []
    for k, (r, pr, st) in res:
        if k == "現行":
            print("引擎對照：現行 日報酬最大差", np.abs(r - R0).max())
        s = show(r, d)
        bp = boot_p(r[m], R0[m], n=1000)
        s.update(name=k, dlog=round(bp[0], 2), p=round(bp[3], 3), prem_py=round(st["prem_py"], 1), cost_py=round(st["cost_py"], 2),
                 pr_max=round(pr.max() * 100, 1), pr_min=round(pr.min() * 100, 1))
        for a, q in (("2006", "2013"), ("2013", "2020"), ("2020", "2027")):
            s["d" + a[2:]] = round(show(r, d, None, a, q)["cagr"] - show(R0, d, None, a, q)["cagr"], 2)
        rows.append(s)
    T = pd.DataFrame(rows).set_index("name")
    T.to_csv(out)
    pd.to_pickle({k: v[0] for k, v in res}, out.replace(".csv", ".pkl"))
    pd.set_option("display.width", 260)
    print(T.to_string())
