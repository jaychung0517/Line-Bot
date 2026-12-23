"""P5 獨立重算：審查程式的 ETF 引擎與訊號＋期交所 csv 結算價；賣價外 5% 買權，持有到期或曝險離開 1 倍。用法同 recheck_p1.py"""
import os, sys
os.environ.setdefault("V1R_DATA", sys.argv[1] + "/data"); sys.path.insert(0, sys.argv[1])
import numpy as np, pandas as pd
import prep, vec
x, s, i0, d, R, N, sus = prep.get()
E = s["e0"][i0:]; r = vec.vsim(R, N, sus, E[:, None], "open1")[0][:, 0]; S = x.close.values[i0:]
ct = pd.read_csv(sys.argv[2] + "/contracts.csv.gz", dtype={"contract_date": str}).set_index("contract_date")
q = pd.concat([pd.read_csv(f"{sys.argv[2]}/txo_{y}.csv.gz", dtype={"contract_date": str}, usecols=["date", "contract_date", "strike_price", "call_put", "settlement_price", "best_bid", "best_ask", "volume"]).query("call_put=='call'") for y in range(2001, 2027)])
T = {k: g.set_index(["contract_date", "strike_price"]) for k, g in q.groupby("date")}
cond = (E > 0) & (E < 1.01); pos = None; o = np.zeros(len(r)); n = 0
for t in range(1, len(r)):
    if pos:
        ym, K, mk, u = pos; end = d[t] >= ct.last_trade_date[ym]
        if end: new, c = max(ct.final_settlement_price[ym] - K, 0), 0.
        else:
            g = T[d[t]].loc[(ym, K)]; new = g.settlement_price; c = 0.
            if not cond[t]: a = g.best_ask; c = min(max(a - new, 0), .3 * new + 3) if a > 0 else .02 * new; c += .5 + .001 * new
        o[t] -= u * (new - mk + c); pos = None if end or not cond[t] else (ym, K, new, u * 1.)
        if pos: pos = (ym, K, new, u)
    if cond[t] and pos is None and d[t] in T:
        g = T[d[t]]; days = (pd.to_datetime(ct.last_trade_date.reindex(g.index.get_level_values(0)).values) - pd.Timestamp(d[t])).days
        g = g[(days >= 20) & (g.volume.values > 0) & (g.best_bid.values > 0)]
        if g.empty: continue
        ym = min(set(g.index.get_level_values(0)), key=lambda k: ct.last_trade_date[k]); h = g.loc[ym]; K = h.index[np.abs(h.index.values - S[t] * 1.05).argmin()]
        if abs(K / S[t] / 1.05 - 1) > .02: continue
        p = h.loc[K]; c = min(max(p.settlement_price - p.best_bid, 0), .3 * p.settlement_price + 3) + .5 + .001 * p.settlement_price
        o[t] -= c / S[t]; pos = (ym, K, p.settlement_price, 1 / S[t]); n += 1
for nm, v in (("現行", r), ("P5", r + o)):
    k = d >= "2006"; g = pd.Series(v[k], index=d[k]); st = vec.st(g.values[:, None]); m = (1 + g).groupby(g.index.str[:7]).prod() - 1
    print(nm, "年化%.2f 回落%.2f PF%.2f" % (st["ann"][0], st["mdd"][0], m[m > 0].sum() / -m[m < 0].sum()), "筆數", n)
