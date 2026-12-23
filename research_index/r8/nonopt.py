"""選擇權以外的角度：N1 執行、N2 平均參數、N3 現金利息、N4 簡化、N6 回落限制。"""
import itertools
import sys

import numpy as np
import pandas as pd

from research_index.r7 import sig
from research_index.r7.core import load
from research_index.r8.eng8 import boot_p, etf_w, run8, show

D = load()
c = D.c
d = D.date[D.start:]
P2 = slice(0, 2)
rows = []
base = sig.baseline(c)


def go(e, fill="open1", slip=0., rc=None, W=None):
    return run8(D.Ron[:, P2], D.Rid[:, P2], D.rcash if rc is None else rc, etf_w(e) if W is None else W, D.start, fill, slip)


R0 = {f: go(base, f)[0] for f in ("open1", "close0", "close1", "half")}


def add(name, e, fill="open1", **k):
    r, t = go(e, fill, **k)
    s = show(r, d, t)
    m = d >= "2006"
    bp = boot_p(r[m], R0["open1"][m], n=2000)
    s.update(name=name, fill=fill, dlog=round(bp[0], 2), p=round(bp[3], 3))
    for a, b in (("2006", "2013"), ("2013", "2020"), ("2020", "2027")):
        s["d" + a[2:]] = round(show(r, d, None, a, b)["cagr"] - show(R0["open1"], d, None, a, b)["cagr"], 2)
    rows.append(s)
    return r


for f in R0:
    add("現行", base, f)
for s in (.001, .002):
    add(f"現行 滑價{s:.1%}", base, slip=s)
# N1 分批
for k in (2, 3, 5):
    add(f"N1 分{k}天進出", pd.Series(base).rolling(k, min_periods=1).mean().to_numpy())
# N2 平均參數（事先列出的合理格點，全部平均，不挑）
bs = [(n, u) for n in (40, 50, 60, 70, 80, 100) for u in (.01, .02, .03)]
B = np.mean([sig.b_state(c, n, u, u) for n, u in bs], 0)
add("N2a B 平均（I、底部不變）", np.mean([sig.baseline(c, n, u, u) for n, u in bs], 0))
full = [dict(n=n, dn=u, up=u, target=t, cap=k, dd=q, conf=f) for n in (40, 60, 80) for u in (.01, .02, .03)
        for t in (15, 20, 25) for k in (1.5,) for q in (20, 25, 30) for f in (10, 20, 40)]
E = np.array([sig.baseline(c, **k) for k in full])
avg = E.mean(0)
add("N2b 全參數平均", avg)


def quant(x, step=.25):
    """不足 step 不調整。"""
    y = np.empty(len(x)); cur = x[0]
    for i, v in enumerate(x):
        if abs(v - cur) >= step or (v < 1e-9 and cur > 0) or (v > 0 and abs(v - x[i - 1]) < 1e-12 and False):
            cur = v
        y[i] = cur
    return y


add("N2c 全參數平均＋0.25 門檻", quant(avg))
cap2 = np.array([sig.baseline(c, **{**k, "cap": 2.0}) for k in full]).mean(0)
add("N2d 全參數平均 I 上限2", quant(cap2))
# N4 零件
b = sig.b_state(c)
bull = c > sig.ema(c, 200)
bot = sig.bottom(c) & b
I = sig.i_expo(b, bull, sig.rvol(c))
one = b.astype(float)
for nm, e in {"N4 只有B": one, "N4 B＋I": I, "N4 B＋底部": np.where(bot, 2., one),
              "N4 B＋I 不看EMA200": sig.i_expo(b, b, sig.rvol(c)),
              "N4 B＋固定1.25＋底部": np.where(bot, 2., one * 1.25), "N4 B＋固定1.5＋底部": np.where(bot, 2., one * 1.5),
              "N4 B＋EMA200上1.5＋底部": np.where(bot, 2., one * np.where(bull, 1.5, 1.)),
              "N4 底部1.5倍": sig.baseline(c, lev=1.5), "N4 I 上限2": sig.baseline(c, cap=2.),
              "N4 買進持有": np.ones(len(c))}.items():
    add(nm, e)
# N6 回落限制：帳戶（現行策略淨值）從高點回落超過 x% → 曝險乘 m，直到回到高點 −y%
r = R0["close1"]
eq = np.r_[np.ones(D.start), np.cumprod(1 + r)]
dd = eq / np.maximum.accumulate(eq) - 1
for x, y, m in ((.10, .05, .5), (.15, .08, .5), (.15, .05, .0)):
    on = np.zeros(len(c), bool); cur = False
    for i in range(len(c)):
        cur = (dd[i] < -y) if cur else (dd[i] < -x)
        on[i] = cur
    add(f"N6 回落{x:.0%}→×{m}", np.where(on, base * m, base))
# N3 現金利率
tb = pd.read_csv(__import__("os").environ["IDX_US"] + "/FRED_DTB3.csv")
tb = pd.Series(pd.to_numeric(tb.iloc[:, 1], errors="coerce").to_numpy(), index=tb.iloc[:, 0].astype(str)).dropna()
us = tb.reindex(tb.index.union(D.date)).ffill().shift(1).reindex(D.date).bfill().to_numpy() / 100
for nm, v in {"N3 現金0%": np.zeros(len(c)), "N3 現金2%": np.full(len(c), .02 / 252), "N3 現金＝美國國庫券利率（無匯率）": us / 252}.items():
    add(nm, base, rc=v)
T = pd.DataFrame(rows).set_index("name")
pd.set_option("display.width", 250)
print(T.to_string())
T.to_csv(sys.argv[1] if len(sys.argv) > 1 else "/home/user/r8/nonopt.csv")
print("B 空手日占比", 1 - b[D.start:].mean())
