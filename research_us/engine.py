"""美股大盤研究：通用 N 標的回測引擎（規格 §6）。

時點同 research_index.engine：T 日收盤決定（trade[T]），T+1 日收盤成交（扣成本），T+2 起吃到新部位報酬。
兩次交易之間各部位隨價格漂移，不自動再平衡。成本：每個非現金標的按成交金額 × cost。
"""
import numpy as np
import pandas as pd

COST = 0.0005


def simulate(returns: pd.DataFrame, weights: pd.DataFrame, trade, assets: tuple[str, ...],
             initial: dict | None = None, cost: float = COST) -> pd.DataFrame:
    n = len(returns)
    init = initial if initial is not None else {"cash": 1.0}
    v = np.array([float(init.get(a, 0.0)) for a in assets])
    R = np.column_stack([returns[f"r_{a}"].to_numpy(float) for a in assets])
    W = np.column_stack([weights[f"w_{a}"].to_numpy(float) for a in assets])
    risky = np.array([a != "cash" for a in assets])
    cash_i = assets.index("cash")
    tr = np.asarray(trade, bool)
    eq = np.empty(n)
    wt = np.empty((n, len(assets)))
    turn = np.zeros(n)
    for t in range(n):
        if t > 0:
            v = v * (1 + R[t])
        e = v.sum()
        if t > 0 and tr[t - 1]:
            tgt = W[t - 1] * e
            d = np.abs(tgt - v)[risky]
            turn[t] = d.sum() / e if e else 0.0
            e -= d.sum() * cost
            v = W[t - 1] * e
            v[cash_i] = e - (v.sum() - v[cash_i])
        eq[t] = e
        wt[t] = v / e if e else 0.0
    out = pd.DataFrame({"date": returns["date"].to_numpy(), "equity": eq, "turnover": turn})
    for i, a in enumerate(assets):
        out[f"w_{a}"] = wt[:, i]
    return out
