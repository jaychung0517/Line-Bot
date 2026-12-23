"""N5 兩個市場：同一套 B＋I＋底部（參數完全不改）同時用在台股和美股。
美股腿用台灣掛牌 ETF 的假設：1 倍＝S&P／那斯達克 100 含息報酬換台幣、內扣 0.6%；
2 倍（期貨型）＝台幣現金利率＋2×（指數含息－美元短率）－1.3%，匯率只影響損益，忽略。
美股訊號：台灣 T 日收盤時已知的美股收盤（不晚於 T−1），和台股一起在 T+1 開盤成交（保守，多等一天）。"""
import os
import sys

import numpy as np
import pandas as pd

from research_index.r7 import sig
from research_index.r7.core import _us, load
from research_index.r8.eng8 import boot_p, etf_w, run8, show

D = load()
us = __import__("pathlib").Path(os.environ["IDX_US"])
idx = pd.Index(D.date)
tb = pd.read_csv(us / "FRED_DTB3.csv")
tb = pd.Series(pd.to_numeric(tb.iloc[:, 1], errors="coerce").to_numpy(), index=tb.iloc[:, 0].astype(str)).dropna()
rf = tb.reindex(tb.index.union(idx)).ffill().shift(1).reindex(idx).bfill().to_numpy() / 25200


def leg(nm, sigsrc):
    p = _us(us, sigsrc, "Close")
    e = pd.Series(sig.baseline(p.to_numpy(float)), index=p.index)      # 用美股自己的交易日算訊號
    e = e.reindex(e.index.union(idx)).ffill().shift(1).reindex(idx).bfill().to_numpy()
    k = D.x[nm.lower()]
    loc = np.r_[0, k[1:] / k[:-1] - 1]
    loc = np.nan_to_num(loc)
    f = D.x["usdtwd"]
    r1 = (1 + loc) * np.r_[1, f[1:] / f[:-1]] - 1 - .006 / 252
    r2 = .01 / 252 + 2 * (loc - rf) - .013 / 252
    return e, np.nan_to_num(r1), r2


e0 = sig.baseline(D.c)
legs = {"S&P": leg("SPY", "SPY"), "NDX": leg("QQQ", "QQQ")}
d = D.date[D.start:]


def port(partner, w, mode="fixed", fill="open1", slip=0., lev=1.):
    """w＝台股比重。mode：fixed 各自獨立；reuse 一邊空手時資金給另一邊。"""
    e1, r1, r2 = legs[partner]
    Ron = np.column_stack([D.Ron[:, 0], D.Ron[:, 1], r1, r2])
    Rid = np.column_stack([D.Rid[:, 0], D.Rid[:, 1], np.zeros(len(r1)), np.zeros(len(r1))])
    a, b = np.full(len(e0), w), np.full(len(e0), 1 - w)
    if mode == "reuse":
        a = np.where(e1 <= 0, 1., w); b = np.where(e0 <= 0, 1., 1 - w)
    if mode == "idle":                       # 台股優先 100%，只有台股空手時才做美股
        a = np.ones(len(e0)); b = np.where(e0 <= 0, 1., 0.)
    W = np.column_stack([etf_w(np.minimum(e0 * lev, 2)) * a[:, None], etf_w(np.minimum(e1 * lev, 2)) * b[:, None]])
    return run8(Ron, Rid, D.rcash, W, D.start, fill, slip)


if __name__ == "__main__":
    R0, t0 = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(e0), D.start, "open1")
    m = d >= "2006"
    rows = []

    def add(nm, r, t):
        s = show(r, d, t); bp = boot_p(r[m], R0[m], n=2000)
        s.update(name=nm, dlog=round(bp[0], 2), p=round(bp[3], 3), corr=round(np.corrcoef(r[m], R0[m])[0, 1], 2))
        for a, b in (("2006", "2013"), ("2013", "2020"), ("2020", "2027")):
            s["d" + a[2:]] = round(show(r, d, None, a, b)["cagr"] - show(R0, d, None, a, b)["cagr"], 2)
        rows.append(s)
    add("現行（只台股）", R0, t0)
    for q in legs:
        add(f"只{q}", *port(q, 0.))
        for md in ("fixed", "reuse"):
            for w in (.7, .5):
                add(f"{q} 台{w:.0%} {md}", *port(q, w, md))
        add(f"{q} 台股空手才做", *port(q, 1., "idle"))
        for lv in (1.25, 1.5):
            add(f"{q} 台50% fixed ×{lv}", *port(q, .5, "fixed", lev=lv))
            add(f"{q} 台50% reuse ×{lv}", *port(q, .5, "reuse", lev=lv))
    T = pd.DataFrame(rows).set_index("name"); pd.set_option("display.width", 250)
    print(T.to_string()); T.to_csv("/home/user/r8/dual.csv")
