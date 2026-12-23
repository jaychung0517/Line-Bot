"""樣本外：1990 年代台股、國外指數。月初平價買權用模型價（IV＝k×(1.6%＋0.49×20日波動＋0.49×60日波動)，
2002–2026 台灣 199 筆真實成交的 k 平均 1.0），到期＝買進後 8 個日曆天。和 V1 審查相同的成交與成本：ETF 收盤隔日成交。
另列「線性加碼」（期貨式 0.5 倍）只看月初效果本身。結果用 O 前綴記錄。"""
import math

import numpy as np
import pandas as pd

from research_index.r7 import sig
from research_index.r7.strategies7 import tom_days
from research_index.r8.eng8 import etf_w, run8, stats
from research_index.r8.optsim import black


def overlay(dates, c, hold, budget, k=1.0, vix=None, hs=.013, days=8):
    """回傳每日損益占權益（以固定預算近似，賣出與到期收益計入當日）。逐日以模型重估。"""
    l = np.diff(np.log(c), prepend=np.log(c[0]))
    s = pd.Series(l)
    iv = (.016 + .49 * s.rolling(20).std() * 252 ** .5 + .49 * s.rolling(60).std() * 252 ** .5).to_numpy() * k
    if vix is not None:
        iv = np.where(np.isfinite(vix), vix / 100 * k, iv)
    day = pd.to_datetime(dates).to_numpy().astype("datetime64[D]").astype(int)
    pnl = np.zeros(len(c)); q = 0.; K = exp = p0 = 0.; tr = []
    for t in range(61, len(c)):
        if q > 0:
            T = max(exp - day[t], 0) / 365
            p = black(c[t], K, T, iv[t], "C")
            pnl[t] += q * (p - p0); p0 = p
            if not hold[t] or T <= 0:
                pnl[t] -= q * p * (hs + .001) * (T > 0); tr.append((dates[t], q * p / budget - 1)); q = 0.
        if hold[t] and q == 0 and np.isfinite(iv[t]):
            K, exp = c[t], day[t] + days
            p0 = black(c[t], K, days / 365, iv[t], "C")
            q = budget / p0
            pnl[t] -= budget * (hs + .001)
    return pnl, tr


def test(dates, c, a, div=.025, k=1.0, vix=None, budgets=(.01, .02), fill="close1", fee1=.0043, drag2=.02, E=None):
    dates = np.asarray(dates, str); c = np.asarray(c, float)
    r = np.r_[0, c[1:] / c[:-1] - 1]
    R1, R2 = r + div / 252 - fee1 / 252, 2 * (r + div / 252) - drag2 / 252
    Rt = np.column_stack([R1, R2])
    E = sig.baseline(c) if E is None else E
    b = sig.b_state(c)
    base, _ = run8(np.zeros_like(Rt), Rt, np.full(len(c), .01 / 252), etf_w(E), 0, fill)
    hold = np.r_[tom_days(dates)[1:], False] & b
    m = dates >= a if isinstance(a, str) else np.arange(len(c)) >= a
    out = {"現行": base[m]}
    for bu in budgets:
        o, tr = overlay(dates, c, hold, bu, k, vix)
        out[f"買權{bu:.0%}"] = (base * (1 - bu * np.r_[0, hold[:-1]]) + o)[m]
    pos = np.r_[0, hold[:-1]] * .5
    out["線性0.5倍"] = (base + pos * r - np.abs(np.diff(np.r_[0, pos])) * 2e-4)[m]
    return out, dates[m], hold[m]


def row(name, res):
    o, d, _ = res
    s = {k: stats(v, d) for k, v in o.items()}
    r = {"市場": name, "年": round(len(d) / 252, 1), "現行": round(s["現行"]["cagr"], 2), "回落": round(s["現行"]["mdd"], 1), "PF": round(s["現行"]["pf_m"], 2)}
    for k in o:
        if k != "現行":
            r[k + " 差"] = round(s[k]["cagr"] - s["現行"]["cagr"], 2)
            r[k + " 回落差"] = round(s[k]["mdd"] - s["現行"]["mdd"], 1)
            r[k + " PF差"] = round(s[k]["pf_m"] - s["現行"]["pf_m"], 2)
    return r


if __name__ == "__main__":
    from research_index.r7.core import load
    D = load()
    T = [row(f"台股2002–2026 模型價 k={k}", test(D.date, D.c, "2002", .034, k)) for k in (1., 1.2)]
    T += [row(f"台股2006–2026 模型價 k={k}", test(D.date, D.c, "2006", .034, k)) for k in (1., 1.2)]
    print(pd.DataFrame(T).to_string())
