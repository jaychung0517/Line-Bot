"""第七輪候選版本（V1～V5）的規則。輸入 core.Data，輸出每日曝險與期貨加碼部位；全部只用決策當時已知的資料。

急跌警報（S）：單日跌幅 > k × 近 w 日日報酬標準差（不含當天），且收盤 < EMA20 → 警報開；收盤 > EMA20 → 警報關。
              k ∈ {2, 2.5, 3} × w ∈ {60, 120} 共 6 票，≥ 3 票成立即為急跌（不挑單一參數）。
月初期貨（TOM）：每月最後一個交易日＋次月前三個交易日的日報酬。月底倒數第二個交易日收盤買進台指期，次月第三個交易日收盤賣出；
              B 出場或急跌警報期間不做（落後一天生效）。
"""
import itertools

import numba as nb
import numpy as np
import pandas as pd

from research_index.r7.sig import b_state, baseline, bottom, ema

KS, WS, VOTES = (2.0, 2.5, 3.0), (60, 120), 3
FUT_COST = 0.00014


@nb.njit(cache=True)
def _latch(on, off):
    o = np.zeros(len(on), nb.boolean)
    cur = False
    for i in range(len(on)):
        if on[i]:
            cur = True
        elif cur and off[i]:
            cur = False
        o[i] = cur
    return o


def shock(c, k=2.5, w=120, span=20):
    c = np.asarray(c, float)
    r = np.r_[0.0, c[1:] / c[:-1] - 1]
    sd = pd.Series(r).rolling(w).std().shift(1).to_numpy()
    e = ema(c, span)
    with np.errstate(invalid="ignore"):
        return _latch((r < -k * sd) & (c < e), c > e)


def shock_vote(c):
    return np.sum([shock(c, k, w) for k, w in itertools.product(KS, WS)], axis=0) >= VOTES


def tom_days(dates, last=1, first=3):
    """該日報酬屬於『月底 last 日＋月初 first 日』視窗。交易日曆事先已知；資料最後一個月未完整時，月底判斷不可靠。"""
    ym = pd.Series(np.asarray(dates)).str[:7]
    pos = ym.groupby(ym).cumcount().to_numpy()
    rev = ym.groupby(ym).cumcount(ascending=False).to_numpy()
    return (rev < last) | (pos < first)


def tom_overlay(window, gate, size, r_tx, cost=FUT_COST, lag=2):
    """期貨加碼的日損益（占權益）。第 t 日持有 ⇔ 視窗日且 gate[t−lag]（T 日收盤判斷、T+1 收盤成交）。進出各扣一次成本。"""
    p = (window & np.r_[np.zeros(lag, bool), gate[:-lag]]).astype(float) * size
    return p * r_tx - np.abs(np.diff(np.r_[0.0, p])) * cost


def versions(c, **base_kw):
    """回傳 {名稱: (每日曝險, 月初期貨倍數, 期貨閘門)}。"""
    b = b_state(c, base_kw.get("n", 60))
    e, s = baseline(c, **base_kw), shock_vote(c)
    on = bottom(c, base_kw.get("dd", 25)) & b
    half, gate = np.where(s, 0.5, 1.0), b & ~s
    lev = base_kw.get("lev", 2.0)
    return {"現行": (e, 0.0, gate),
            "V1": (e * half, 0.0, gate),
            "V2": (np.where(on, lev, b * 1.0) * ~s, 0.0, gate),
            "V3": (e * half, 0.5, gate),
            "V4": (e * half, 1.0, gate),
            "V5": (np.where(on, np.maximum(e, 3.0), e) * half, 1.0, gate)}
