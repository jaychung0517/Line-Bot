"""臺指選擇權真實價格（期交所一般交易時段每日行情，含收盤時最佳買賣價）。

標價（mark）：最佳買賣價都有且價差合理 → 中價；否則結算價；再否則收盤價。
成交：買進付最佳賣價、賣出收最佳買價；沒有有效報價時由引擎的價差假設補。"""
import glob
import os
import pickle
import re

import numpy as np
import pandas as pd


def _load(folder, idx):
    ix = {k: i for i, k in enumerate(idx)}
    parts = []
    for f in sorted(glob.glob(folder + "/txo_[0-9]*.csv.gz")):
        d = pd.read_csv(f, dtype={"contract_date": str})
        if "trading_session" in d:
            d = d[d.trading_session.isin(["position", "一般"])]
        d["t"] = d.date.map(ix)
        parts.append(d.dropna(subset=["t"]))
    d = pd.concat(parts, ignore_index=True)
    d["t"] = d.t.astype(int)
    d["contract_date"] = d.contract_date.str.strip()
    return d


class RealPx:
    def __init__(self, folder, idx, c):
        idx = [str(x) for x in idx]
        q = pd.read_csv(folder + "/contracts.csv.gz", dtype={"contract_date": str})
        self.final = dict(zip(q.contract_date, q.final_settlement_price))        # 官方最後結算價（2008-11 以前為次日結算）
        cache = f"/home/user/r8/realpx_{len(glob.glob(folder + '/txo_[0-9]*'))}.pkl"
        if os.path.exists(cache):
            self.exp, self.tab, self.cover = pickle.load(open(cache, "rb"))
            return
        d = _load(folder, idx)
        self.exp = d.groupby("contract_date").t.max().to_dict()          # 契約最後出現日＝到期日（尾端未到期的另處理）
        lastt = d.t.max()
        yrs = set(d.date.str[:4])
        self.cover = np.array([x[:4] in yrs for x in idx])
        # 未到期或跨到缺資料年度的契約不能用最後出現日
        bad = {y for y, t in self.exp.items() if t == lastt or idx[t][:4] != re.match(r"\d{4}", y).group() and idx[t][5:7] == "12" and y[4:6] != "12"
               or (t + 1 < len(idx) and not self.cover[min(t + 1, len(idx) - 1)] and y[4:6] != "12")}
        for y in bad:
            self.exp.pop(y)
        d["m"] = d.strike_price / c[d.t.to_numpy()]
        d = d[(d.m > .7) & (d.m < 1.3)]
        bid, ask = d.best_bid.to_numpy(float), d.best_ask.to_numpy(float)
        mid = (bid + ask) / 2
        ok = (bid > 0) & (ask >= bid) & ((ask - bid) <= np.maximum(.25 * mid, 3))
        sp, cl = d.settlement_price.to_numpy(float), d.close.to_numpy(float)
        d["mark"] = np.where(ok, mid, np.where(sp > 0, sp, cl))
        d["bid"], d["ask"] = np.where(ok, bid, np.nan), np.where(ok, ask, np.nan)
        d = d[d.mark > 0]
        d["cp"] = np.where(d.call_put.astype(str).str.lower().str.startswith(("c", "買")), "C", "P")
        self.tab = {}
        for (t, y, cp), g in d.sort_values("strike_price").groupby(["t", "contract_date", "cp"]):
            self.tab[t, y, cp] = (g.strike_price.to_numpy(float), g.mark.to_numpy(), g.bid.to_numpy(), g.ask.to_numpy(), g.volume.to_numpy(float))
        pickle.dump((self.exp, self.tab, self.cover), open(cache, "wb"))

    def _row(self, t, y, K, cp):
        g = self.tab.get((t, y, cp))
        if g is None:
            return None
        j = np.searchsorted(g[0], K)
        return (g, j) if j < len(g[0]) and g[0][j] == K else None

    def get(self, key):
        t, y, K, cp = key
        r = self._row(t, y, K, cp)
        return None if r is None else r[0][1][r[1]]

    def quote(self, t, y, K, cp):
        r = self._row(t, y, K, cp)
        return (np.nan, np.nan) if r is None else (r[0][2][r[1]], r[0][3][r[1]])

    def strikes(self, t, y, cp):
        g = self.tab.get((t, y, cp))
        if g is None:
            return None
        k = g[0][(g[4] > 0) & np.isfinite(g[3])]
        return k if len(k) else g[0]

    def fwd(self, t, y, S):
        """買賣權平價推出的遠期價（近價履約價、兩邊都有報價）。"""
        a, b = self.tab.get((t, y, "C")), self.tab.get((t, y, "P"))
        if a is None or b is None:
            return None
        k = np.intersect1d(a[0], b[0])
        k = k[np.argsort(np.abs(k - S))[:3]]
        v = [x + a[1][np.searchsorted(a[0], x)] - b[1][np.searchsorted(b[0], x)] for x in k]
        return float(np.median(v)) if v else None
