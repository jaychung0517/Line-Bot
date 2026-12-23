"""第七輪研究核心：向量化資料、numba 回測引擎、績效與統計檢定。

時點（fill）：
  "close1"  T 日收盤決定 → T+1 收盤成交（前六輪的假設，預設）
  "open1"   T 日收盤決定 → T+1 開盤成交（實際上線的做法）
  "close0"  T 日收盤決定 → T 收盤成交（盤後定價交易 14:00–14:30 的理想情況）
資產欄：0050、正 2、US1（標普 500 含息，台幣或美元）、US2（那斯達克 100）、台指期（名目，不占本金）；其餘為現金。
"""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd

from research_index.instruments import CASH, daily_returns

ASSETS = ["50", "l2", "spy", "qqq", "tx"]
FEE = 0.001425 * 0.28
#                 0050           正2            標普/那指 ETF（台股掛牌同費率＋較寬價差）     台指期
BUY = np.array([FEE, FEE, FEE + 0.0005, FEE + 0.0005, 0.00014])
SELL = np.array([FEE + 0.001, FEE + 0.001, FEE + 0.0015, FEE + 0.0015, 0.00014])
ISFUT = np.array([False, False, False, False, True])


@nb.njit(cache=True)
def sim(Ron, Rid, rcash, W, trade, roll, buy, sell, isfut, w0, fill):
    """回傳每日權益。fill：0＝close1、1＝open1、2＝close0。W、trade 為 T 日收盤的決定。"""
    n, K = W.shape
    v = np.zeros(K)
    fut = 0.0
    kf = -1
    for k in range(K):
        if isfut[k]:
            kf = k
            fut = w0[k]
        else:
            v[k] = w0[k]
    cash = 1.0 - v.sum()
    eq = np.empty(n)
    turn = np.zeros(n)

    for t in range(n):
        if t > 0:
            cash *= 1 + rcash[t]
            for k in range(K):
                if not isfut[k]:
                    v[k] *= 1 + Ron[t, k]
            pl = fut * Ron[t, kf]
            cash += pl
            fut += pl
        for step in range(2):
            do = False
            if step == 0:
                do = fill == 1 and t > 0 and trade[t - 1]
                j = t - 1
            else:
                do = (fill == 0 and t > 0 and trade[t - 1]) or (fill == 2 and trade[t])
                j = t - 1 if fill == 0 else t
            if do:
                e = v.sum() + cash
                cost = 0.0
                for k in range(K):
                    cur = fut if isfut[k] else v[k]
                    d = W[j, k] * e - cur
                    if d > 0:
                        cost += d * buy[k]
                    else:
                        cost += -d * sell[k]
                    turn[t] += abs(d) / e
                e -= cost
                s = 0.0
                for k in range(K):
                    if isfut[k]:
                        fut = W[j, k] * e
                    else:
                        v[k] = W[j, k] * e
                        s += v[k]
                cash = e - s
            if step == 0 and t > 0:
                for k in range(K):
                    if not isfut[k]:
                        v[k] *= 1 + Rid[t, k]
                pl = fut * Rid[t, kf]
                cash += pl
                fut += pl
                if roll[t] and fut != 0:
                    cash -= abs(fut) * 2 * buy[kf]
        eq[t] = v.sum() + cash
    return eq, turn


# ------------------------------------------------------------------ 資料
@dataclass
class Data:
    date: np.ndarray
    c: np.ndarray                      # 加權指數收盤
    Ron: np.ndarray
    Rid: np.ndarray
    rcash: np.ndarray
    roll: np.ndarray
    start: int
    x: dict = field(default_factory=dict)     # 其他決策時點可得的序列

    def __len__(self):
        return len(self.c)


def _us(raw: Path, name, col="Adj_Close"):
    d = pd.DataFrame(json.loads((raw / f"USStockPrice_{name}.json").read_text())["data"])
    return d.drop_duplicates("date").set_index("date")[col].astype(float).sort_index()


def near_overnight(raw, idx):
    """台指期一般交易時段：當日最近月契約的開盤 ÷ 同一契約前一交易日收盤 − 1。缺資料回傳 NaN。"""
    f = pd.DataFrame(json.loads((Path(raw) / "TaiwanFuturesDaily_TX.json").read_text())["data"])
    f = f[(f.trading_session == "position") & f.contract_date.str.fullmatch(r"\d{6}") & (f.close > 0) & (f.open > 0)
          & (f.volume > 0) & f.date.isin(idx)].sort_values(["date", "contract_date"])
    prev = f.set_index(["date", "contract_date"])["close"].to_dict()
    near = f.groupby("date").first().reindex(idx)
    p = np.r_[[None], np.asarray(idx)[:-1]]
    return np.array([o / prev[(q, c)] - 1 if isinstance(c, str) and (q, c) in prev else np.nan
                     for o, c, q in zip(near["open"], near["contract_date"], p)])


def load(raw=None, us=None, tx=None, start="2000-01-04", fx=None) -> Data:
    """資料位置可用環境變數指定：IDX_RAW（第一輪原始資料）、IDX_US（美股原始資料）、IDX_TX（txday.py 產生的台指期日彙總）、IDX_FX（美元兌台幣）。"""
    raw = Path(raw or os.getenv("IDX_RAW", "raw"))
    us = Path(us or os.getenv("IDX_US", "us_raw"))
    tx = tx or os.getenv("IDX_TX", "tx_daily.pkl")
    fx = fx or os.getenv("IDX_FX")
    s = pd.read_parquet(raw / "idx_series.parquet").sort_values("date").reset_index(drop=True)
    r = daily_returns(s)
    s = s.iloc[1:].reset_index(drop=True)
    d = r["date"].to_numpy(str)
    idx = pd.Index(d)
    txd = pd.read_pickle(tx).reindex(idx)
    # 期貨隔夜報酬（日盤收盤 → 次日日盤開盤）；2001 前以加權指數開盤代替
    on_tx = near_overnight(raw, idx)                       # 同一個契約月份的開盤÷前一日收盤，換月日不會混月份
    on_ix = np.array(s["taiex_open"] / s["taiex_close"].shift() - 1)
    on_ix[0] = 0
    on = np.where(np.isfinite(on_tx), on_tx, on_ix)

    def etf_on(name, adjcol, rawcol, lev):
        o = pd.DataFrame(json.loads((raw / f"TaiwanStockPrice_{name}.json").read_text())["data"])
        o = o.drop_duplicates("date").set_index("date")["open"].astype(float).reindex(idx).to_numpy()
        a, cl = s[adjcol].to_numpy(float), s[rawcol].to_numpy(float)
        ao = np.where(o > 0, o * a / cl, np.nan)
        last = pd.Series(a).ffill().to_numpy()
        act = np.r_[np.nan, ao[1:] / last[:-1] - 1]
        halted = np.r_[False, np.isnan(a[1:]) & np.isfinite(last[:-1])]       # 上市後停牌：隔夜報酬為 0
        return np.where(halted, 0.0, np.where(np.isfinite(act), act, lev * on))

    r50, rl2, rtx = (r[k].to_numpy(float) for k in ("r_50", "r_l2", "r_tx"))
    Ron = np.zeros((len(d), 5))
    Rtot = np.zeros((len(d), 5))
    Ron[:, 0], Rtot[:, 0] = etf_on("0050", "etf50_adj", "etf50", 1), r50
    Ron[:, 1], Rtot[:, 1] = etf_on("00631L", "l2_adj", "l2", 2), rl2
    Ron[:, 4], Rtot[:, 4] = on, rtx
    # 美股：台灣 t 收盤 → t+1 收盤之間經過的是美股 t 日盤。先把美股收盤對齊到「台灣 t 日收盤時已知的最後一個美股收盤」（日期 < t）
    x = {}
    fxs = None if fx is None else pd.read_pickle(fx)
    for k, nm in ((2, "SPY"), (3, "QQQ")):
        p = _us(us, nm)
        known = p.reindex(p.index.union(idx)).ffill().shift(1).reindex(idx)       # 嚴格早於 t
        x[nm.lower()] = known.to_numpy()
        rr = known.pct_change(fill_method=None).fillna(0).to_numpy()
        if fxs is not None:                                                       # 換算台幣
            f = fxs.reindex(fxs.index.union(idx)).ffill().shift(1).reindex(idx).ffill().bfill()
            rr = (1 + rr) * (1 + f.pct_change().fillna(0).to_numpy()) - 1
            x["usdtwd"] = f.to_numpy()
        Rtot[:, k] = rr - 0.006 / 252 - 0.3 * 0.015 / 252                          # 台灣掛牌 ETF 內扣約 0.6%＋股息預扣
        Ron[:, k] = Rtot[:, k]                                                    # 開盤時已反映隔夜美股
    for nm, key in (("^VIX", "vix"), ("^GSPC", "spx")):
        p = _us(us, nm, "Close")
        x[key] = p.reindex(p.index.union(idx)).ffill().shift(1).reindex(idx).to_numpy()
    Rid = (1 + Rtot) / (1 + Ron) - 1
    Ron[0] = Rid[0] = 0
    x["tr"] = np.cumprod(1 + np.nan_to_num(r["r_tr"].to_numpy(float)))
    x["high"], x["low"], x["open"] = (s[f"taiex_{k}"].to_numpy(float) for k in ("high", "low", "open"))
    x["basis"] = (s["tx_front"].to_numpy(float) / s["taiex_close"].to_numpy(float) - 1)
    x["c50"] = np.cumprod(1 + r50)
    for k in txd.columns:
        x["tx_" + k] = txd[k].to_numpy(float)
    return Data(d, s["taiex_close"].to_numpy(float), Ron, Rid, r["r_cash"].to_numpy(float),
                r["tx_roll"].to_numpy(bool), int(np.flatnonzero(d >= start)[0]), x)


# ------------------------------------------------------------------ 執行
FILL = {"close1": 0, "open1": 1, "close0": 2}


def weights(expo, vehicle="l2"):
    """曝險 0～2（正 2）或任意倍數（期貨／正 2 超過 2 倍的部分用期貨）→ 權重。"""
    e = np.asarray(expo, float)
    W = np.zeros((len(e), 5))
    if vehicle == "l2":
        ee = np.clip(e, 0, 2)
        W[:, 1] = np.clip(ee - 1, 0, 1)
        W[:, 0] = np.where(ee > 1, 2 - ee, ee)
        W[:, 4] = np.minimum(e, 0) + np.maximum(e - 2, 0)
    elif vehicle == "tx":                # 0050 最多 70%，其餘 30% 現金當保證金，缺的曝險用期貨補
        W[:, 0] = np.clip(e, 0, 0.7)
        W[:, 4] = e - W[:, 0]
    return W


def flags(W):
    return np.r_[False, np.abs(np.diff(W, axis=0)).sum(1) > 1e-12]


def run(D: Data, W, fill="close1", costmult=1.0, trade=None, start=None):
    """回傳從 start 起的日報酬序列（第一天為 0）。"""
    a = D.start if start is None else start
    if W.ndim == 1:
        W = weights(W)
    tr = flags(W) if trade is None else trade
    w0 = np.zeros(5)
    w0[0] = 1.0
    eq, turn = sim(D.Ron[a:], D.Rid[a:], D.rcash[a:], W[a:], tr[a:], D.roll[a:], BUY * costmult, SELL * costmult,
                   ISFUT, w0, FILL[fill])
    return np.r_[0.0, eq[1:] / eq[:-1] - 1], turn


# ------------------------------------------------------------------ 績效
def _pf(r):
    g, l = r[r > 0].sum(), -r[r < 0].sum()
    return g / l if l > 0 else np.nan


def group_ret(r, key):
    """依連續或不連續的 key 分組複利報酬。"""
    return pd.Series(np.log1p(r)).groupby(np.asarray(key)).sum().pipe(np.expm1)


def segments(expo_eff):
    """曝險 > 0 的連續區間編號（一進一出＝一筆交易）；空手為 -1。"""
    on = expo_eff > 1e-9
    k = np.cumsum(on & ~np.r_[False, on[:-1]])
    return np.where(on, k, -1)


def stats(r, dates, turn=None, expo_eff=None, rf=0.01):
    r = np.asarray(r, float)
    n = len(r)
    eq = np.cumprod(1 + r)
    peak = np.maximum.accumulate(np.r_[1.0, eq])[1:]
    dd = eq / peak - 1
    yrs = n / 252
    cagr = eq[-1] ** (1 / yrs) - 1
    ex = r - rf / 252
    y = group_ret(r, pd.Series(dates).str[:4])
    m = group_ret(r, pd.Series(dates).str[:7])
    under = longest = 0
    for z in dd < -1e-12:
        under = under + 1 if z else 0
        longest = max(longest, under)
    out = {"cagr": cagr * 100, "mdd": dd.min() * 100, "mar": cagr / abs(dd.min()), "worst_y": y.min() * 100,
           "vol": r.std() * np.sqrt(252) * 100, "sharpe": ex.mean() / r.std() * np.sqrt(252),
           "sortino": ex.mean() / np.sqrt((np.minimum(ex, 0) ** 2).mean()) * np.sqrt(252),
           "pf_d": _pf(r), "pf_m": _pf(m.to_numpy()), "uw_days": longest, "uw_pct": (dd < -1e-12).mean() * 100,
           "ulcer": np.sqrt((dd ** 2).mean()) * 100}
    if turn is not None:
        out["tpy"] = (turn > 0.02).sum() / yrs
    if expo_eff is not None:
        sg = segments(expo_eff)
        t = group_ret(r[sg >= 0], sg[sg >= 0])
        out.update(pf_t=_pf(t.to_numpy()), n_t=len(t), win_t=(t > 0).mean() * 100)
    p = np.asarray(dates) >= "2015"
    if p.any() and not p.all():
        q = np.cumprod(1 + r[p])
        out["cagr15"] = (q[-1] ** (252 / p.sum()) - 1) * 100
        out["mdd15"] = (q / np.maximum.accumulate(np.r_[1, q])[1:] - 1).min() * 100
    return out


def walk_forward(R: np.ndarray, dates, first=2006, crit="mar"):
    """R：n × 組數 日報酬（2000 起）。每年用過去資料挑 crit 最高者套到當年，回傳串接日報酬與每年選中序號。"""
    yr = pd.Series(dates).str[:4].astype(int).to_numpy()
    EQ = np.cumprod(1 + R, axis=0)
    DD = EQ / np.maximum.accumulate(EQ, axis=0) - 1
    out, picks = [], []
    for y in range(first, yr[-1] + 1):
        i = np.flatnonzero(yr < y)[-1]
        c = EQ[i] ** (252 / (i + 1)) - 1
        if crit == "mar":
            sc = c / np.maximum(np.abs(DD[:i + 1].min(0)), 0.01)
        elif crit == "cagr":
            sc = c
        elif crit == "sharpe":
            x = R[:i + 1]
            sc = x.mean(0) / x.std(0)
        k = int(np.argmax(sc))
        picks.append((y, k))
        out.append(R[yr == y, k])
    return np.concatenate(out), picks
