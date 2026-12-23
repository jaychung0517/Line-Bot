"""P1／P2 的獨立重算：不使用 r7、r8 的引擎、訊號或價格類別。
ETF 腿用審查程式（v1_review 的 mydata／mysig／vec）；選擇權腿直接讀期交所 csv，逐筆重算。
刻意不同的做法：履約價用『買權賣權結算價最接近』的那一檔；每日用結算價評價；到期用官方最後結算價。
用法：recheck_p1.py 審查程式資料夾 txo 資料夾 [價差倍數]"""
import os
import sys

os.environ.setdefault("V1R_DATA", sys.argv[1] + "/data")
sys.path.insert(0, sys.argv[1])
import numpy as np
import pandas as pd
import prep
import vec

x, s, i0, d, R, N, sus = prep.get()
E = s["e0"][i0:][:, None]
r, _ = vec.vsim(R, N, sus, E, "open1")
r = r[:, 0]
hold = s["b"][i0:]
S = x.close.values[i0:]
mult = float(sys.argv[3]) if len(sys.argv) > 3 else 1.
# 月底最後一個交易日與下月前三個交易日的報酬 → 前一天收盤買、第三個交易日收盤賣
mon = np.array([z[:7] for z in d])
first = np.r_[True, mon[1:] != mon[:-1]]
fi = np.flatnonzero(first)
ct = pd.read_csv(sys.argv[2] + "/contracts.csv.gz", dtype={"contract_date": str}).set_index("contract_date")
T = {}
for y in range(2001, 2027):
    q = pd.read_csv(f"{sys.argv[2]}/txo_{y}.csv.gz", dtype={"contract_date": str}, usecols=["date", "contract_date", "strike_price", "call_put", "settlement_price", "best_bid", "best_ask", "volume"])
    need = set()
    for a in fi:
        need |= set(d[max(a - 2, 0):a + 3])
    T.update({k: g for k, g in q[q.date.isin(need)].groupby("date")})
trades = []
for a in fi:
    b, e = a - 2, a + 2                       # b 收盤買、e 收盤賣（a＝月初第一個交易日）
    if b < 0 or not hold[b] or d[b] < "2001-12-24":
        # B 可能在視窗中途才進場
        b = next((k for k in range(max(a - 1, 0), min(a + 2, len(d))) if hold[k] and d[k] >= "2001-12-24"), None)
        if b is None:
            continue
    e = min(e, len(d) - 1)
    out = next((k for k in range(b + 1, e) if not hold[k]), e)
    if out <= b:
        continue
    g = T.get(d[b])
    if g is None:
        continue
    lt = g.contract_date.map(ct.last_trade_date)
    ok = g[(pd.to_datetime(lt) - pd.Timestamp(d[b])).dt.days >= 6]
    if ok.empty:
        continue
    ym = min(ok.contract_date.unique(), key=lambda k: (ct.last_trade_date[k], k))
    p = ok[ok.contract_date == ym].pivot_table(index="strike_price", columns="call_put", values=["settlement_price", "best_ask", "volume"])
    p = p[(p[("best_ask", "call")] > 0) & (p[("volume", "call")] > 0)]
    if p.empty:
        continue
    K = (p[("settlement_price", "call")] - p[("settlement_price", "put")]).abs().idxmin()
    sp, ask = p.loc[K, ("settlement_price", "call")], p.loc[K, ("best_ask", "call")]
    buy = sp + mult * max(ask - sp, 0) if ask < sp * 1.35 + 3 else sp * 1.02
    marks = {}
    for k in range(b + 1, out + 1):
        if d[k] >= ct.last_trade_date[ym]:
            marks[k] = max(ct.final_settlement_price[ym] - K, 0)
            out = k
            break
        h = T[d[k]]
        h = h[(h.contract_date == ym) & (h.strike_price == K) & (h.call_put == "call")].iloc[0]
        marks[k] = h.settlement_price
        last = h
    if d[out] < ct.last_trade_date[ym]:
        bid = last.best_bid
        sell = last.settlement_price - mult * max(last.settlement_price - bid, 0) if bid > last.settlement_price * .65 - 3 else last.settlement_price * .97
        net = sell * .999 - .5
    else:
        net = marks[out]
    trades.append((b, out, ym, K, sp, buy, net, marks))
tr = pd.DataFrame([(d[t[0]], d[t[1]], t[2], t[3], t[5], t[6], t[6] / (t[5] * 1.001 + .5) - 1) for t in trades], columns="買 賣 契約 履約價 買價 賣得 報酬".split())
tr.to_csv("/home/user/r8/recheck_trades.csv", index=False)
print("筆數", len(tr), "平均", tr.報酬.mean().round(3), "中位", tr.報酬.median().round(3), "勝率", (tr.報酬 > 0).mean().round(3))


def account(bu):
    V = 1.; eq = np.ones(len(r)); tb = {t[0]: t for t in trades}; cur = None; q = mk = 0.
    for t in range(1, len(r)):
        w = q * mk / V if cur else 0.
        V2 = V * (1 + (1 - w) * r[t])
        if cur and t in cur[7]:
            new = cur[6] if t == cur[1] else cur[7][t]
            V2 += q * (new - mk); mk = new
            if t == cur[1]:
                cur = None; q = 0.
        if t in tb and cur is None:
            cur = tb[t]; q = bu * V2 / (cur[5] * 1.001 + .5)
            V2 -= q * (cur[5] * 1.001 + .5 - cur[4]); mk = cur[4]
        V = V2; eq[t] = V
    return eq


for nm, bu in (("現行", 0.), ("P1", .01), ("P2", .02)):
    e = pd.Series(account(bu), index=d); e.attrs = {}
    g = e.pct_change().fillna(0); g = g[g.index >= "2006"]; st = vec.st(g.values[:, None])
    m = (1 + g).groupby(g.index.str[:7]).prod() - 1; y = (1 + g).groupby(g.index.str[:4]).prod() - 1
    print(nm, "年化%.2f 回落%.2f PF%.2f 最差年%.2f" % (st["ann"][0], st["mdd"][0], m[m > 0].sum() / -m[m < 0].sum(), y.min() * 100))
