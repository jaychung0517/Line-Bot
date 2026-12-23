"""第八輪選擇權回測引擎。

帳戶＝ETF（0050／00631L，T+1 開盤調整）＋現金＋臺指選擇權（歐式、現金結算、每點 50 元，回測用連續口數，口數限制另算）。
- 選擇權在 13:45 收盤，晚於現貨 13:30，所以 T 日訊號可在 T 日選擇權收盤價成交。
- 價格來源：Real（實際收盤價）優先；沒有真實資料的日子用 Model（隱含波動率模型，估計值）。
- 成本：手續費每口 25 元（0.5 點）、交易稅＝權利金 0.1%、買賣價差半邊＝max(0.5 點, 權利金 1%)，深價內另有下限（標的 0.05%）。
- 到期用當日加權指數收盤計算內含價值（官方為最後 30 分鐘均價，差異忽略），結算稅 0.002%（標的）。
"""
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from research_index.r7.core import BUY, SELL
from research_index.r8.eng8 import etf_w

FEE_PT, TAX, HS_PCT, HS_MIN = 0.5, 0.001, 0.01, 0.5


def ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def black(F, K, T, s, cp):
    if T <= 0 or s <= 0:
        return max(F - K, 0.) if cp == "C" else max(K - F, 0.)
    v = s * math.sqrt(T)
    a = (math.log(F / K) + v * v / 2) / v
    return F * ncdf(a) - K * ncdf(a - v) if cp == "C" else K * ncdf(v - a) - F * ncdf(-a)


@dataclass
class Leg:
    exp: int          # 到期日在交易日曆中的序號（可能超過資料尾端）
    ym: str
    K: float
    cp: str
    q: float          # 口數單位：占權益倍數換算後的指數單位數（正買負賣）
    mark: float
    iv: float


class Market:
    """D：r7 的 Data。fut：{(日期序號, 契約月)：期貨收盤}；exps：[(契約, 到期序號)]。"""

    def __init__(self, D, futjson, ivmult=1.0, ivadd=0.0, real=None, spread=1.0, skew=1.0, weekly=True):
        self.weekly = weekly
        self.nreal = self.nmodel = 0
        self.D, self.c, self.n = D, D.c, len(D.c)
        self.iv_mult, self.iv_add, self.real, self.spread, self.skew = ivmult, ivadd, real, spread, skew
        l = pd.Series(np.log(D.c)).diff()
        rv20 = (l.rolling(20, min_periods=5).std() * 252 ** .5).bfill().to_numpy()
        rv60 = (l.rolling(60, min_periods=5).std() * 252 ** .5).bfill().to_numpy()
        self.a = (.245 * rv20 + .359 * rv60 + .402 * D.x["vix"] / 100) * ivmult + ivadd   # 2011–2014 真實價格校準，R² 0.91
        f = futjson
        ix = {k: i for i, k in enumerate(D.date)}
        self.fut = {(ix[a], y): p for a, y, p in zip(f.date, f.contract_date, f.close) if a in ix and p > 0}
        g = f.groupby("contract_date").date.max()
        last = str(D.date[-1])
        self.exps = []
        for y, m in g.items():
            if m < D.date[0]:
                continue
            if m >= last:                                                  # 尚未到期：第三個星期三
                x = pd.Timestamp(int(y[:4]), int(y[4:]), 1)
                w = x + pd.Timedelta(days=(2 - x.dayofweek) % 7 + 14)
                self.exps.append((y, self.n - 1 + len(pd.bdate_range(last, w)) - 1))
            elif m in ix:
                self.exps.append((y, ix[m]))
        if real is not None:                                               # 有真實資料的週選（及月選）用實際最後交易日
            known = dict(self.exps)
            known.update({y: e for y, e in real.exp.items()})
            self.exps = list(known.items())
        self.exps.sort(key=lambda z: (z[1], z[0]))
        self.day = pd.to_datetime(D.date).to_numpy().astype("datetime64[D]").astype(int)

    def cal(self, t, e):
        return (self.day[e] - self.day[t]) if e < self.n else (self.day[-1] - self.day[t]) + int((e - self.n + 1) * 7 / 5)

    def F(self, t, ym):
        if self.real is not None:
            f = self.real.fwd(t, ym, self.c[t])
            if f and abs(f / self.c[t] - 1) < .08:
                return f
        return self.fut.get((t, ym)) or self.c[t]

    def iv(self, t, F, K, T):
        a = self.a[t]
        m = math.log(K / F) / math.sqrt(max(T, 5 / 365))
        s = a + self.skew * (-.55 * a * m + .19 * (.16 / a) * m * m)
        return min(max(s, .5 * a), 2.5 * a)

    def pick(self, t, mind):
        """剩餘日曆天 ≥ mind 的最近月契約。"""
        for y, e in self.exps:
            if e > t and self.cal(t, e) >= mind:
                if len(y) > 6 and (not self.weekly or self.real is None or (t, y, "C") not in self.real.tab):
                    continue
                if self.real is not None and self.real.cover[t] and (t, y, "C") not in self.real.tab:
                    continue
                return y, e
        return None

    def price(self, t, ym, e, K, cp, leg=None):
        if e <= t:
            x = self.real.final.get(ym, np.nan) if self.real is not None else np.nan
            return black(x if x > 0 else self.c[e], K, 0, 0, cp)
        if self.real is not None:
            p = self.real.get((t, ym, K, cp))
            if p is not None:
                self.nreal += 1
                return p
            self.nmodel += 1
        T = self.cal(t, e) / 365
        F = self.F(t, ym)
        return black(F, K, T, self.iv(t, F, K, T), cp)

    def strike(self, t, ym, K, cp):
        g = 50 if self.c[t] < 3000 else 100
        if self.real is not None:
            ks = self.real.strikes(t, ym, cp)
            if ks is not None and len(ks):
                k = ks[np.argmin(np.abs(ks - K))]
                if abs(k / K - 1) < .015:
                    return float(k)
        return round(K / g) * g * 1.0

    def cost(self, p, S, t=None, leg=None, side=0):
        """每單位指數的單邊成本（點）。side：+1 買、−1 賣。"""
        if self.real is not None and leg is not None:
            q = self.real.quote(t, *leg)[1 if side > 0 else 0]
            if np.isfinite(q):
                return FEE_PT + TAX * p + self.spread * max(side * (q - p), 0.)
        return FEE_PT + TAX * p + self.spread * max(HS_MIN, HS_PCT * p if p < .06 * S else .0006 * S + .002 * p)


def simulate(M: Market, E, rule, start, reserve=0.0, etf_fill="open1"):
    """rule(t) → (key, [(moneyness, cp, units, mindays)], roll_days)；key 改變或剩餘天數 ≤ roll_days 時重建。
    units：名目本金占權益倍數。回傳日報酬、每日選擇權權利金占比、統計。"""
    D = M.D
    W = etf_w(np.asarray(E, float)) * (1 - reserve)
    n = M.n
    h = np.array([1. - reserve, 0.])
    c = reserve
    legs = []
    key = None
    eq = np.ones(n)
    prem = np.zeros(n)
    spent = paid_cost = pnl = 0.
    short_min = 0.
    pend = False
    b0, s0 = BUY[0], SELL[0]
    Ron, Rid, rc = D.Ron[:, :2], D.Rid[:, :2], D.rcash

    def rebalance(h, c, w):
        V = h.sum() + c
        Vn = V
        for _ in range(6):
            x = w * Vn - h
            Vn = V - np.clip(x, 0, None).sum() * b0 - np.clip(-x, 0, None).sum() * s0
        return w * Vn, Vn * (1 - w.sum())

    for t in range(start + 1, n):
        c *= 1 + rc[t] if c > 0 else 1
        h = h * (1 + Ron[t])
        if pend or np.abs(W[t - 1] - W[t - 2]).sum() > 1e-9:
            h, c = rebalance(h, c, W[t - 1])
            pend = False
        h = h * (1 + Rid[t])
        ov0 = sum(l.q * l.mark for l in legs)
        keep = []
        for l in legs:
            p = M.price(t, l.ym, l.exp, l.K, l.cp)
            if l.exp <= t:
                c += l.q * p - abs(l.q) * 2e-5 * M.c[t] * (p > 0)
                pnl += l.q * (p - l.mark)
                continue
            pnl += l.q * (p - l.mark)
            l.mark = p
            keep.append(l)
        exp_happened = len(keep) < len(legs)
        legs = keep
        k, spec, roll = rule(t)
        due = legs and any(M.cal(t, l.exp) <= roll for l in legs)
        if k != key or due or (exp_happened and spec):
            for l in legs:
                cc = M.cost(l.mark, M.c[t], t, (l.ym, l.K, l.cp), -1 if l.q > 0 else 1) * abs(l.q)
                c += l.q * l.mark - cc
                paid_cost += cc / eq[t - 1]
            had = bool(legs) or exp_happened
            legs = []
            key = k
            if spec:
                V = h.sum() + c
                for m, cp, u, mind in spec:
                    z = M.pick(t, mind)
                    if z is None:
                        continue
                    ym, e = z
                    K = M.strike(t, ym, M.F(t, ym) * m, cp)
                    p = M.price(t, ym, e, K, cp)
                    q = u * V / M.c[t] if not isinstance(u, tuple) else u[1] * u[0] * V / p   # (預算, 方向)：權利金固定占權益比例
                    cc = M.cost(p, M.c[t], t, (ym, K, cp), 1 if q > 0 else -1) * abs(q)
                    c -= q * p + cc
                    paid_cost += cc / V
                    spent += q * p / V
                    legs.append(Leg(e, ym, K, cp, q, p, 0.))
                if not legs:                       # 當天沒有可買的契約 → 隔天再試
                    key = None
            if legs or had:                                        # 現金與 ETF 重新配平（同日收盤，計成本）
                w = W[t]if (np.abs(W[t] - W[t - 1]).sum() < 1e-9) else W[t - 1]
                tot = h.sum() + c
                if c < -1e-12 or abs(c / tot - (1 - w.sum())) > .02:
                    h, c = rebalance(h, c, w)
        ov = sum(l.q * l.mark for l in legs)
        eq[t] = h.sum() + c + ov
        prem[t] = ov / eq[t]
        short_min = min(short_min, prem[t])
        if eq[t] <= 0:
            eq[t:] = 1e-9
            break
    yrs = (n - start) / 252
    return np.r_[0., eq[start + 1:] / eq[start:-1] - 1], prem[start:], dict(prem_py=spent / yrs * 100, cost_py=paid_cost / yrs * 100)


def futures_frame(raw):
    import json
    from pathlib import Path
    f = pd.DataFrame(json.loads((Path(raw) / "TaiwanFuturesDaily_TX.json").read_text())["data"])
    f = f[(f.trading_session == "position") & f.contract_date.str.fullmatch(r"\d{6}")]
    f = f.assign(close=np.where(f.close > 0, f.close, f.settlement_price))
    return f[["date", "contract_date", "close"]]
