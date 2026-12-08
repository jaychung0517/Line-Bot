"""GG 波段：資金模擬（規格 §5）。

輸入一組（版本 × 進場 × 出場）的逐筆交易表與還原收盤寬表，逐日模擬：
  進場日開盤前以前一日收盤的狀態決定是否進場與股數；當日賣出依逐筆模擬的 fills；收盤計算淨值。
  F：固定風險 1%。D：回撤分級（漸進式曝險）。大盤弱勢（TAIEX < EMA21）時風險減半、只做 A+（兩者皆然）。
交易表欄位：code, entry_date, entry_price, stop, R, be_date（停損移到保本的生效日，可為 None）,
  score, grade, rs_pct, market_up, industry, fills（[(date, 比例, 價格, 原因)]）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from research_v2.gg_swing.trades import COST_SPEC, Costs

LEVELS = ("順風", "正常", "警戒", "防守", "停手")
LEVEL_RISK = (0.0125, 0.01, 0.005, 0.0025, 0.0)
LEVEL_MAXPOS = (5, 5, 3, 2, 0)
LEVEL_GRADES = ({"A+", "A", "B"}, {"A+", "A", "B"}, {"A+", "A"}, {"A+"}, set())
HALT_DAYS = 5


@dataclass(frozen=True)
class PortfolioRules:
    equity: float = 300_000
    risk: float = 0.01
    max_pos_pct: float = 0.20
    max_positions: int = 5
    max_per_industry: int = 2
    max_exposure: float = 0.80
    max_open_risk: float = 0.05
    tiers: bool = False                     # True = D 回撤分級
    cost: Costs = COST_SPEC


@dataclass
class _Pos:
    t: dict
    shares: int
    left: int
    cash_in: float
    cash_out: float = 0.0
    fills: list = field(default_factory=list)


class _Tier:
    """漸進式曝險狀態機（降級立即；升級一次一級且最近 3 筆至少 2 筆獲利；停手 5 日後回到防守）。"""

    def __init__(self):
        self.level = 1
        self.halt_left = 0
        self.halt_dd = None
        self.consec = 0
        self.results: list[float] = []

    def on_close_trade(self, r: float):
        self.results.append(r)
        self.consec = self.consec + 1 if r <= 0 else 0

    def _target(self, dd: float) -> int:
        new_halt = self.consec >= 8 or (dd > 0.15 and (self.halt_dd is None or dd > self.halt_dd + 0.05))
        if new_halt:
            return 4
        if dd >= 0.10 or self.consec >= 5 or dd > 0.15:
            return 3
        if dd >= 0.05:
            return 2
        last10 = self.results[-10:]
        if dd <= 1e-12 and len(last10) == 10 and np.mean(last10) > 0:
            return 0
        return 1

    def update(self, dd: float):
        if dd < 0.10:
            self.halt_dd = None
        if self.halt_left > 0:
            self.halt_left -= 1
            if self.halt_left == 0:
                self.level = 3
            return
        tgt = self._target(dd)
        if tgt == 4:
            self.level, self.halt_left, self.halt_dd, self.consec = 4, HALT_DAYS, dd, 0
        elif tgt > self.level:
            self.level = tgt
        elif tgt < self.level:
            if self.level == 1 or sum(r > 0 for r in self.results[-3:]) >= 2:
                self.level -= 1


def simulate(trades: pd.DataFrame, close_wide: pd.DataFrame, rules: PortfolioRules = PortfolioRules()):
    """close_wide：index = 交易日（字串，排序），columns = code，已向前補值的還原收盤。
    回傳 (nav DataFrame, 實際成交交易 DataFrame, 略過原因計數 dict)。"""
    c = rules.cost
    dates = list(close_wide.index)
    by_entry = {d: g.sort_values(["score", "rs_pct"], ascending=False) for d, g in trades.groupby("entry_date")}
    cash, nav_prev, mv_prev = rules.equity, rules.equity, 0.0
    peak = rules.equity
    held: dict[str, _Pos] = {}
    tier = _Tier()
    nav_rows, done, skips = [], [], {}

    def skip(why):
        skips[why] = skips.get(why, 0) + 1

    for d in dates:
        level = tier.level if rules.tiers else 1
        risk = LEVEL_RISK[level] if rules.tiers else rules.risk
        maxpos = min(rules.max_positions, LEVEL_MAXPOS[level]) if rules.tiers else rules.max_positions
        grades = LEVEL_GRADES[level] if rules.tiers else LEVEL_GRADES[1]
        # 1. 進場（用前一日收盤的淨值與持股狀態）
        mv_now = mv_prev
        open_risk = sum(p.left * max(0.0, p.t["entry_price"] - p.t["stop"]) for p in held.values()
                        if not isinstance(p.t["be_date"], str) or d < p.t["be_date"])
        n_hold = len(held)
        ind_count: dict[str, int] = {}
        for p in held.values():
            ind_count[p.t["industry"]] = ind_count.get(p.t["industry"], 0) + 1
        for _, t in by_entry.get(d, pd.DataFrame()).iterrows():
            r = risk
            if not t["market_up"]:
                if t["grade"] != "A+":
                    skip("大盤弱勢非A+"); continue
                r /= 2
            if t["code"] in held:
                skip("已持有"); continue
            if level == 4 and rules.tiers:
                skip("停手"); continue
            if t["grade"] not in grades:
                skip("等級不符分級"); continue
            if n_hold >= maxpos:
                skip("持股數已滿"); continue
            if ind_count.get(t["industry"], 0) >= rules.max_per_industry:
                skip("同產業已滿"); continue
            px, per_risk = t["entry_price"], t["entry_price"] - t["stop"]
            buy_px = px * (1 + c.fee + c.slip)
            caps = [math.floor(nav_prev * r / t["R"]),
                    math.floor(nav_prev * rules.max_pos_pct / px),
                    math.floor(max(0.0, nav_prev * rules.max_exposure - mv_now) / px),
                    math.floor(max(0.0, nav_prev * rules.max_open_risk - open_risk) / per_risk) if per_risk > 0 else 0,
                    math.floor(cash / buy_px)]
            sh = min(caps)
            if sh < 1:
                skip(["風險額度為0", "單檔上限", "總市值上限", "未平倉風險上限", "現金不足"][int(np.argmin(caps))])
                continue
            cost_in = sh * buy_px
            cash -= cost_in
            held[t["code"]] = _Pos(t=t.to_dict(), shares=sh, left=sh, cash_in=cost_in)
            n_hold += 1
            ind_count[t["industry"]] = ind_count.get(t["industry"], 0) + 1
            mv_now += sh * px
            open_risk += sh * per_risk
        # 2. 賣出
        for code in list(held):
            p = held[code]
            for fd, frac, price, why in p.t["fills"]:
                if fd != d:
                    continue
                sold_frac = sum(f for f, _ in p.fills) + frac
                n = p.left if sold_frac >= 1 - 1e-9 else min(p.left, int(round(frac * p.shares)))
                p.left -= n
                p.fills.append((frac, why))
                p.cash_out += n * price * (1 - c.fee - c.tax - c.slip)
                cash += n * price * (1 - c.fee - c.tax - c.slip)
            if p.left == 0 and p.fills and sum(f for f, _ in p.fills) >= 1 - 1e-9:
                pnl = p.cash_out - p.cash_in
                rr = pnl / (p.shares * p.t["R"])
                done.append({"code": code, "entry_date": p.t["entry_date"], "exit_date": d, "shares": p.shares,
                             "pnl": pnl, "R": rr, "grade": p.t["grade"], "level": LEVELS[level]})
                tier.on_close_trade(rr)
                del held[code]
        # 3. 收盤
        row = close_wide.loc[d]
        mv_prev = float(sum(p.left * row.get(code, np.nan) if np.isfinite(row.get(code, np.nan))
                            else p.left * p.t["entry_price"] for code, p in held.items()))
        nav_prev = cash + mv_prev
        peak = max(peak, nav_prev)
        dd = 1 - nav_prev / peak
        if rules.tiers:
            tier.update(dd)
        nav_rows.append({"date": d, "nav": nav_prev, "cash": cash, "mv": mv_prev, "n_pos": len(held),
                         "level": LEVELS[tier.level] if rules.tiers else ""})
    return pd.DataFrame(nav_rows), pd.DataFrame(done), skips


def metrics(nav: pd.DataFrame) -> dict:
    v = nav["nav"].to_numpy(float)
    dt = pd.to_datetime(nav["date"])
    years = (dt.iloc[-1] - dt.iloc[0]).days / 365.25
    cagr = (v[-1] / v[0]) ** (1 / years) - 1 if years > 0 else math.nan
    mdd = float((v / np.maximum.accumulate(v) - 1).min())
    yr = nav.assign(y=dt.dt.year).groupby("y")["nav"].agg(["first", "last"])
    prev_last = yr["last"].shift(1).fillna(yr["first"])
    yearly = (yr["last"] / prev_last - 1).to_dict()
    exposure = float((nav["mv"] / nav["nav"]).mean())
    return {"cagr": cagr, "mdd": mdd, "worst_year": min(yearly.values()), "yearly": yearly,
            "exposure": exposure, "final": v[-1]}
