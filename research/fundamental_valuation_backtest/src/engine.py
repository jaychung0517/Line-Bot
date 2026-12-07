"""投組回測引擎（第 5、7 節）：等權、成本、漲跌停、停牌下市、閒置現金 C0／C1。

每個交易日 t 的順序
  1. 開盤前：持股遇除權息／減資／面額變更 → 股數 ÷ 係數（財富不變，等同以參考價再投入）
  2. 開盤：執行掛單（先賣後買）。開盤漲停鎖死買不到、跌停鎖死賣不掉、無成交 → 順延下一交易日
     （買單最晚保留到下一個評估日；賣單一直順延）。C1：買股前先賣 0050 補足現金，交易後剩餘現金買 0050
  3. 已下市（t 超過最後交易日）的持股：以最後收盤價出場
  4. 收盤：市值結算（停牌沿用最後收盤）
  5. 收盤：價格類出場條件 → 次日開盤賣出
  6. 評估日收盤：基本面出場、更新目標價；依排名補滿空位 → 次日開盤買進（部位金額 = 當日淨值 ÷ N）

成本：手續費 0.1425% × 折扣（最低 20 元）、賣出證交稅 0.3%（ETF 0.1%）、滑價買賣各 0.1%。
主測（100 萬）允許零碎股數；小資金（30 萬）以整數股（零股）計。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .exits import ExitRule, Position
from .signals import rank_day

LIMIT_SWITCH = pd.Timestamp("2015-06-01")   # 漲跌幅 7% → 10%


def tick(p: float) -> float:
    return 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1.0 if p < 1000 else 5.0


def limit_prices(ref: float, limit: float) -> tuple[float, float]:
    up = ref * (1 + limit)
    up = math.floor(up / tick(up) + 1e-9) * tick(up)
    dn = ref * (1 - limit)
    dn = math.ceil(dn / tick(dn) - 1e-9) * tick(dn)
    return up, dn


# ------------------------------------------------------------------ 市場資料矩陣
@dataclass
class MarketData:
    dates: pd.DatetimeIndex
    stocks: list
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    money: np.ndarray
    factor: np.ndarray
    close_ff: np.ndarray
    cumf: np.ndarray
    adj_close: np.ndarray
    adj_low: np.ndarray
    ma60_adj: np.ndarray
    ema21_adj: np.ndarray
    money_ma20: np.ndarray
    last_idx: np.ndarray

    @property
    def col(self):
        return {s: j for j, s in enumerate(self.stocks)}


def build_market(price: pd.DataFrame, factors: pd.DataFrame, cal: pd.DatetimeIndex, stocks=None) -> MarketData:
    px = price.copy()
    px["date"] = pd.to_datetime(px["date"]).astype("datetime64[ns]")
    px = px[px["date"].isin(cal)]
    stocks = sorted(stocks if stocks is not None else px["stock_id"].unique())
    px = px[px["stock_id"].isin(stocks)]

    def mat(c):
        return px.pivot_table(index="date", columns="stock_id", values=c, aggfunc="last").reindex(index=cal, columns=stocks)

    o, h, lo, c, v, m = (mat(k) for k in ("open", "high", "low", "close", "volume", "money"))
    bad = ~(c > 0)
    for x in (o, h, lo, c):
        x[bad] = np.nan
    v, m = v.fillna(0), m.fillna(0)
    f = pd.DataFrame(1.0, index=cal, columns=stocks)
    if factors is not None and len(factors):
        ff = factors[factors["stock_id"].isin(stocks)].copy()
        ff["date"] = pd.to_datetime(ff["date"]).astype("datetime64[ns]")
        ff = ff[ff["date"].isin(cal)]
        for r in ff.itertuples():
            f.at[r.date, r.stock_id] *= r.factor
    cumf = f.cumprod()
    c_ff = c.ffill()
    adj = c_ff / cumf
    adj_low = lo / cumf
    last_idx = np.array([(np.flatnonzero(~np.isnan(c[s].values)).max() if c[s].notna().any() else -1) for s in stocks])
    return MarketData(cal, stocks, o.values, h.values, lo.values, c.values, v.values, m.values, f.values,
                      c_ff.values, cumf.values, adj.values, adj_low.values,
                      adj.rolling(60, min_periods=60).mean().values,
                      adj.ewm(span=21, adjust=False, min_periods=21).mean().values,
                      m.rolling(20, min_periods=20).mean().values, last_idx)


# ------------------------------------------------------------------ 成本
class Costs:
    def __init__(self, c: dict):
        self.rate = c["commission_rate"] * c["commission_discount"]
        self.min = c["commission_min"]
        self.tax = c["tax_sell"]
        self.slip = c["slippage"]

    def commission(self, value: float) -> float:
        return max(self.min, value * self.rate) if value > 0 else 0.0

    def buy(self, px: float, budget: float, integer: bool):
        """回傳（股數、成交價、總支出）。"""
        ex = px * (1 + self.slip)
        if budget <= self.min or ex <= 0:
            return 0.0, ex, 0.0
        q = budget / (ex * (1 + self.rate))
        if q * ex * self.rate < self.min:          # 適用最低手續費
            q = (budget - self.min) / ex
        if integer:
            q = math.floor(q)
            while q > 0 and q * ex + self.commission(q * ex) > budget + 1e-6:
                q -= 1
        if q <= 0:
            return 0.0, ex, 0.0
        return q, ex, q * ex + self.commission(q * ex)

    def sell(self, px: float, qty: float, tax: float | None = None):
        ex = px * (1 - self.slip)
        gross = qty * ex
        return ex, gross - self.commission(gross) - gross * (self.tax if tax is None else tax)


# ------------------------------------------------------------------ 0050（C1 現金）
@dataclass
class Etf:
    open: np.ndarray
    close_ff: np.ndarray
    factor: np.ndarray


def build_etf(price: pd.DataFrame, factors: pd.DataFrame, cal: pd.DatetimeIndex) -> Etf:
    p = price.copy()
    p["date"] = pd.to_datetime(p["date"]).astype("datetime64[ns]")
    p = p.set_index("date").reindex(cal)
    f = pd.Series(1.0, index=cal)
    for r in factors.itertuples():
        d = pd.Timestamp(r.date)
        if d in f.index:
            f[d] *= r.factor
    o = p["open"].where(p["open"] > 0)
    return Etf(o.values, p["close"].where(p["close"] > 0).ffill().values, f.values)


# ------------------------------------------------------------------ 引擎
def run_backtest(md: MarketData, feats: pd.DataFrame, eligible: np.ndarray, eval_dates, cfg: dict,
                 start: str, end: str, exit_method: str | None = None, n_max: int | None = None,
                 cash_mode: str | None = None, capital: float | None = None, integer_shares: bool = False,
                 etf: Etf | None = None, base_x3: str = "X3a", entry_cfg: dict | None = None,
                 costs_cfg: dict | None = None) -> dict:
    pcfg = cfg["portfolio"]
    n = n_max or pcfg["n_max"]
    method = exit_method or cfg["exit"]["method"]
    cash_mode = cash_mode or pcfg["cash_mode"]
    ecfg = entry_cfg or cfg["entry"]
    costs = Costs(costs_cfg or cfg["costs"])
    rule = ExitRule(method, cfg["exit"], n, base_x3)
    col = md.col
    dates = md.dates
    t0, t1 = dates.searchsorted(pd.Timestamp(start)), dates.searchsorted(pd.Timestamp(end), "right") - 1
    ev_set = set(pd.DatetimeIndex(eval_dates))
    fb = {d: g for d, g in feats.groupby("date")} if len(feats) else {}

    cash = float(capital or pcfg["initial_capital"])
    etf_q = 0.0
    pos: dict[str, Position] = {}
    sell_orders: dict[str, str] = {}          # sid -> 原因
    buy_orders: dict[str, float] = {}         # sid -> 目標金額
    pending_signal: dict = {}
    pending_target: dict = {}
    trades, navs, logs = [], [], []
    turnover = 0.0

    def etf_value(t):
        return etf_q * etf.close_ff[t] if etf is not None and etf_q else 0.0

    def nav_at(t):
        v = cash + etf_value(t)
        for p in pos.values():
            v += p.qty * np.nan_to_num(md.close_ff[t, p.j])
        return v

    def close_position(p, t, ex_px, proceeds, reason):
        nonlocal cash, turnover
        cash += proceeds
        turnover += p.qty * ex_px
        adj_exit = md.adj_close[t, p.j] if not np.isnan(md.close[t, p.j]) else md.adj_close[md.last_idx[p.j], p.j]
        trades.append(dict(stock_id=p.sid, signal_date=p.signal_date, entry_date=dates[p.entry_t], exit_date=dates[t],
                           hold_days=int(t - p.entry_t), cost=p.cost, proceeds=proceeds, ret=proceeds / p.cost - 1,
                           pnl=proceeds - p.cost, reason=reason,
                           max_ret=(p.max_adj_close / p.entry_adj - 1) if not np.isnan(p.max_adj_close) else np.nan,
                           exit_adj=adj_exit, entry_adj=p.entry_adj))
        del pos[p.sid]

    def etf_sell(t, need):
        nonlocal cash, etf_q
        if etf is None or etf_q <= 0 or np.isnan(etf.open[t]):
            return
        ex = etf.open[t] * (1 - costs.slip)
        q = min(etf_q, need / (ex * (1 - costs.rate - 0.001)) + 1e-9)
        _, net = costs.sell(etf.open[t], q, tax=0.001)
        etf_q -= q
        cash += net

    def etf_buy(t):
        nonlocal cash, etf_q
        if etf is None or np.isnan(etf.open[t]) or cash < 1000:
            return
        q, ex, spend = costs.buy(etf.open[t], cash, integer_shares)
        if q > 0:
            etf_q += q
            cash -= spend

    for t in range(t0, t1 + 1):
        d = dates[t]
        traded_today = False
        # 1. 公司行動
        for p in pos.values():
            f = md.factor[t, p.j]
            if f != 1.0:
                p.qty /= f
        if etf is not None and etf_q and etf.factor[t] != 1.0:
            etf_q /= etf.factor[t]
        limit = 0.07 if d < LIMIT_SWITCH else 0.10
        # 2a. 賣單
        for sid in list(sell_orders):
            p = pos.get(sid)
            if p is None:
                sell_orders.pop(sid)
                continue
            o = md.open[t, p.j]
            if np.isnan(o) or md.volume[t, p.j] <= 0:
                continue
            ref = md.close_ff[t - 1, p.j] * md.factor[t, p.j]
            _, dn = limit_prices(ref, limit)
            if o <= dn + 1e-9 and o == md.low[t, p.j]:
                continue                                   # 跌停鎖死賣不掉
            ex, net = costs.sell(o, p.qty)
            close_position(p, t, ex, net, sell_orders.pop(sid))
            traded_today = True
        # 2b. 買單
        if buy_orders:
            need = sum(buy_orders.values())
            if cash_mode == "C1" and cash < need:
                etf_sell(t, need - cash)
            for sid in list(buy_orders):
                j = col[sid]
                o = md.open[t, j]
                if np.isnan(o) or md.volume[t, j] <= 0:
                    continue
                ref = md.close_ff[t - 1, j] * md.factor[t, j]
                up, _ = limit_prices(ref, limit)
                if o >= up - 1e-9 and o == md.high[t, j]:
                    continue                               # 漲停鎖死買不到
                budget = min(buy_orders[sid], cash)
                q, ex, spend = costs.buy(o, budget, integer_shares)
                buy_orders.pop(sid)
                if q <= 0 or spend < 1000:
                    continue
                cash -= spend
                turnover += q * ex
                lo = max(0, t - 60)
                pre_low = np.nanmin(md.adj_low[lo:t, j]) if t > lo and np.isfinite(md.adj_low[lo:t, j]).any() else np.nan
                p = Position(sid, j, q, t, ex / md.cumf[t, j], spend, pre_low_adj=pre_low,
                             signal_date=pending_signal.get(sid))
                p.target_adj = pending_target.get(sid, np.nan)
                pos[sid] = p
                traded_today = True
        if cash_mode == "C1" and (traded_today or (t == t0)) and cash > 1000:
            etf_buy(t)
        # 3. 下市
        for sid in list(pos):
            p = pos[sid]
            if t > md.last_idx[p.j]:
                last = md.last_idx[p.j]
                ex, net = costs.sell(md.close_ff[last, p.j], p.qty)
                close_position(p, t, ex, net, "下市／停止交易")
                sell_orders.pop(sid, None)
        # 4. 收盤市值
        nav = nav_at(t)
        # 5. 價格類出場
        for sid, p in pos.items():
            if sid in sell_orders or np.isnan(md.close[t, p.j]):
                continue
            r = rule.daily(p, md.adj_close[t, p.j], md.ma60_adj[t, p.j])
            if r:
                sell_orders[sid] = r
        # 6. 評估日
        if d in ev_set:
            buy_orders.clear()                             # 未成交買單作廢，重新評估
            pending_signal, pending_target = {}, {}
            fd = fb.get(d)
            elig = {md.stocks[j] for j in np.flatnonzero(eligible[t])}
            ranked = rank_day(fd, elig, set(pos), ecfg) if fd is not None and len(fd) else pd.DataFrame()
            for sid, p in pos.items():
                row = ranked.loc[sid] if sid in ranked.index else (
                    fd.set_index("stock_id").loc[sid] if fd is not None and sid in set(fd["stock_id"]) else None)
                if row is not None and pd.notna(row.get("target_price", np.nan)):
                    p.target_adj = row["target_price"] / md.cumf[t, p.j]
                ur = ranked.loc[sid, "univ_rank"] if sid in ranked.index else np.nan
                if sid not in sell_orders:
                    r = rule.on_eval(p, row, ur)
                    if r:
                        sell_orders[sid] = r
            slots = n - (len(pos) - len(sell_orders))
            if slots > 0 and len(ranked):
                cand = ranked[ranked["qualifies"]].sort_values("entry_score", ascending=False)
                cand = cand[~cand.index.isin(pos)]
                for sid in cand.index[:slots]:
                    buy_orders[sid] = nav / n
                    pending_signal[sid] = d
                    pending_target[sid] = cand.loc[sid, "target_price"] / md.cumf[t, col[sid]]
            logs.append(dict(date=d, n_qualify=int(ranked["qualifies"].sum()) if len(ranked) else 0,
                             n_eligible=len(elig), n_hold=len(pos), n_buy=len(buy_orders), n_sell=len(sell_orders)))
        navs.append(dict(date=d, nav=nav, cash=cash, etf=etf_value(t), n_hold=len(pos)))

    # 期末：未平倉部位以期末收盤價計（不扣出場成本，另列）
    open_pos = [dict(stock_id=p.sid, entry_date=dates[p.entry_t], qty=p.qty, cost=p.cost,
                     value=p.qty * md.close_ff[t1, p.j]) for p in pos.values()]
    return dict(nav=pd.DataFrame(navs).set_index("date"), trades=pd.DataFrame(trades), eval_log=pd.DataFrame(logs),
                open_positions=pd.DataFrame(open_pos), turnover=turnover,
                params=dict(exit=method, n=n, cash_mode=cash_mode, capital=capital or pcfg["initial_capital"],
                            integer_shares=integer_shares, base_x3=base_x3, entry=ecfg))
