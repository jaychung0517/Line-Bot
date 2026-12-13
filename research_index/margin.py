"""台股大盤研究第五輪：融資買正 2 的回測引擎（規格 2026-12-03-index-round5-design）。

plan：base（不融資時 0050 佔權益比例，1＝全 0050、0＝全現金）、y（融資正 2 市值佔權益）。
融資：自備 FUND、借 1−FUND；0050 部位 ＝ base − FUND × y。T 日收盤決定、T+1 收盤成交。
維持率 ＝ 正 2 市值 ÷ 融資金額；收盤 < CALL → 追繳，DELAY 個交易日後仍 < 初始維持率則依 policy 處理：
  "liquidate"：正 2 全賣還款、剩餘買回 0050，該段（y 回到 0 前）不再融資；
  "topup"：先用現金、再賣 0050 還款到初始維持率，都不夠才斷頭。
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from research_index.engine import Costs


@dataclass(frozen=True)
class MarginTerms:
    rate: float = 0.065     # 融資年利率
    fund: float = 0.4       # 自備比例
    call: float = 1.30      # 追繳維持率
    delay: int = 2          # 追繳到處分的交易日


def simulate_margin(returns: pd.DataFrame, plan: pd.DataFrame, trade, policy="liquidate",
                    terms: MarginTerms = MarginTerms(), costs: Costs = Costs()) -> pd.DataFrame:
    n = len(returns)
    r50, rl2, rc = (returns[k].to_numpy(float) for k in ("r_50", "r_l2", "r_cash"))
    base, y = plan["base"].to_numpy(float), plan["y"].to_numpy(float)
    tr = np.asarray(trade, bool)
    init_ratio = 1 / (1 - terms.fund)
    v50, vl2, cash, loan = base[0], 0.0, 1 - base[0], 0.0
    blocked, call_day = False, None
    calls = liqs = 0
    out = {k: np.zeros(n) for k in ("equity", "w_50", "w_l2", "w_tx", "turnover", "loan", "interest")}
    flags = np.zeros(n, int)                     # 1 追繳、2 斷頭、3 補繳

    def costed(d50, dl2):
        return abs(d50) * costs.fee + max(-d50, 0) * costs.etf_tax + abs(dl2) * costs.fee + max(-dl2, 0) * costs.etf_tax

    for t in range(n):
        interest = 0.0
        if t > 0:
            v50 *= 1 + r50[t]
            vl2 *= 1 + rl2[t]
            cash *= 1 + rc[t]
            interest = loan * terms.rate / 252
            loan += interest
        if blocked and y[t - 1 if t else 0] <= 0:
            blocked = False
        e = v50 + vl2 + cash - loan
        turn = 0.0
        if call_day is not None and t >= call_day + terms.delay:
            call_day = None
            if loan > 0 and vl2 / loan < init_ratio:
                need = loan - (1 - terms.fund) * vl2               # 還這麼多才回到初始維持率
                use_cash = min(max(cash, 0.0), need)               # 補繳先用現金，不夠再賣 0050
                rest = need - use_cash
                if policy == "topup" and v50 * (1 - costs.fee - costs.etf_tax) >= rest:
                    sell = rest / (1 - costs.fee - costs.etf_tax)
                    cash -= use_cash
                    v50 -= sell
                    loan -= need
                    turn += sell / e if e > 0 else 0
                    flags[t] = 3
                else:                                            # 斷頭：正 2 全賣還款，剩餘買回 0050
                    proceeds = vl2 * (1 - costs.fee - costs.etf_tax)
                    turn += vl2 / e if e > 0 else 0
                    cash += proceeds - loan
                    vl2, loan = 0.0, 0.0
                    buy = max(cash, 0.0) if base[t - 1] > 0 else 0.0
                    v50 += buy * (1 - costs.fee)
                    cash -= buy
                    blocked = True
                    liqs += 1
                    flags[t] = 2
                e = v50 + vl2 + cash - loan
        if t > 0 and tr[t - 1]:
            k = t - 1
            yy = 0.0 if blocked else y[k]
            t50, tl2 = (base[k] - terms.fund * yy) * e, yy * e
            cost = costed(t50 - v50, tl2 - vl2)
            turn += (abs(t50 - v50) + abs(tl2 - vl2)) / e if e > 0 else 0
            e -= cost
            v50, vl2 = (base[k] - terms.fund * yy) * e, yy * e
            loan = (1 - terms.fund) * vl2
            cash = e - v50 - vl2 + loan
        if call_day is None and loan > 0 and vl2 / loan < terms.call:
            call_day = t
            calls += 1
            flags[t] = max(flags[t], 1)
        e = v50 + vl2 + cash - loan
        out["equity"][t] = e
        out["w_50"][t], out["w_l2"][t] = (v50 / e, vl2 / e) if e > 0 else (0, 0)
        out["turnover"][t], out["loan"][t] = turn, loan / e if e > 0 else 0
        out["interest"][t] = interest / e if e > 0 else 0
    df = pd.DataFrame({"date": returns["date"].to_numpy(), **out, "flag": flags})
    df.attrs.update(calls=calls, liquidations=liqs)
    return df
