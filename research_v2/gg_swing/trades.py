"""GG 波段：進場成交與六種出場模擬（規格 §3–§4）。

所有價格為還原價（同一檔股票、已剔除旗標列的連續陣列）。i 為訊號日索引，e = i+1 為進場日（第 1 日）。
回傳 fills：[(j, 比例, 價格, 原因)]，比例合計 1；資料結束仍持有者 status = "OPEN_END"，最後一列以最後收盤計價。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

ENTRY_MODES = ("L", "O8")
EXITS = ("X0", "X1", "X2", "X3", "X4", "X5")
LIMIT_UP = 0.095
MAX_STOP, MIN_STOP = 0.08, 0.015
MAX_HOLD, TIME_STOP_DAY, FAIL_DAYS = 15, 5, 2


@dataclass(frozen=True)
class Costs:
    fee: float          # 手續費（買賣各一次）
    tax: float          # 證交稅（賣出）
    slip: float         # 滑價（每邊，比例）

    @property
    def round_trip(self) -> float:
        return self.fee * 2 + self.tax + self.slip * 2


COST_SPEC = Costs(0.001425, 0.003, 0.001)
COST_MAIN = Costs(0.001425 * 0.28, 0.003, 0.0)


def fill_entry(O, H, L, C, i, mode: str):
    """回傳 (status, price)。status：OK / NO_DATA / LIMIT_UP_OPEN / GAP_SKIP / NOT_FILLED。"""
    e = i + 1
    if e >= len(O) or not (np.isfinite(O[e]) and np.isfinite(C[i])):
        return "NO_DATA", None
    gap = O[e] / C[i] - 1
    if gap >= LIMIT_UP:
        return "LIMIT_UP_OPEN", None
    if mode == "O8":
        return ("OK", float(O[e])) if gap <= 0.08 else ("GAP_SKIP", None)
    if mode != "L":
        raise ValueError(mode)
    limit = C[i] * 1.01
    if O[e] <= limit:
        return "OK", float(O[e])
    if gap > 0.03:
        return "GAP_SKIP", None
    return ("OK", float(limit)) if L[e] <= limit else ("NOT_FILLED", None)


def plan_stop(entry: float, stop_ref: float, cost: Costs = COST_SPEC):
    """回傳 (stop, R_per_share, note) 或 (None, None, 原因)。R 含每股來回成本（規格 §停損與部位）。"""
    dist = (entry - stop_ref) / entry
    if dist > MAX_STOP:
        return None, None, "STOP_TOO_FAR"
    stop, note = stop_ref, ""
    if dist < MIN_STOP:
        stop, note = entry * (1 - MIN_STOP), "STOP_WIDENED"
    return stop, entry - stop + entry * cost.round_trip, note


def _locked_down(H, L, C, j) -> bool:
    return H[j] == L[j] and C[j - 1] > 0 and L[j] / C[j - 1] - 1 <= -LIMIT_UP


def simulate(O, H, L, C, ema: dict, i: int, entry: float, stop: float, R: float, pivot: float, exit_id: str,
             cost: Costs = COST_SPEC) -> dict:
    """ema：{9, 10, 21: 陣列}。回傳 dict(fills, status, hit2r_j, max_j)。"""
    if exit_id not in EXITS:
        raise ValueError(exit_id)
    e, n = i + 1, len(C)
    target = entry + 2 * R
    one_r = entry + R
    breakeven = entry * (1 + cost.round_trip)
    rem = 1.0
    fills = []
    hit2r_j = None
    hit1r = False
    deviated = False
    pending = None          # (比例或 "ALL", 原因)：下一個可成交日開盤賣出
    third = 1 / 3

    def sell(j, frac, px, why):
        nonlocal rem
        frac = min(frac, rem)
        if frac > 1e-12:
            fills.append((j, frac, float(px), why))
            rem -= frac

    j = e
    while j < n and rem > 1e-12:
        k = j - e + 1
        locked = _locked_down(H, L, C, j) if j > 0 else False
        # 1. 前一日排定的開盤賣出
        if pending is not None and not locked:
            frac, why = pending
            sell(j, rem if frac == "ALL" else frac, O[j], why)
            pending = None
            if rem <= 1e-12:
                break
        # 2. 盤中停損（先於停利）
        if not locked:
            if O[j] <= stop:
                sell(j, rem, O[j], "STOP")
                break
            if L[j] <= stop:
                sell(j, rem, stop, "STOP")
                break
        elif C[j] <= stop:
            pending = ("ALL", "STOP_LOCKED")
            j += 1
            continue
        # 3. +2R 停利
        if hit2r_j is None and H[j] >= target and not locked:
            px = O[j] if (j > e and O[j] >= target) else target
            if exit_id == "X3":
                sell(j, rem, px, "TARGET_2R")
                break
            sell(j, third, px, "TARGET_2R")
            hit2r_j = j
        if H[j] >= one_r:
            hit1r = True
        # 4. 收盤判斷：最長持有、時間停損（當日收盤出場）
        close_exit = None
        if k >= MAX_HOLD:
            close_exit = "MAX_HOLD"
        elif k == TIME_STOP_DAY and not hit1r:
            close_exit = "TIME_STOP"
        if close_exit:
            if locked:
                pending = ("ALL", close_exit)
                j += 1
                continue
            sell(j, rem, C[j], close_exit)
            break
        # 5. 收盤判斷：隔日開盤出場（突破失敗 > 均線追蹤 > 乖離）
        nxt = None
        if k <= FAIL_DAYS and C[j] < pivot * 0.98:
            nxt = ("ALL", "BREAKOUT_FAIL")
        else:
            if exit_id in ("X0", "X1", "X2", "X4") and not deviated and j >= 3 and (
                    C[j] > ema[9][j] * 1.15 or C[j] / C[j - 3] - 1 > 0.25):
                deviated = True
                nxt = (third, "EXTENDED")
            trail = None
            if exit_id in ("X0", "X2") or (exit_id == "X1" and hit2r_j is not None):
                line = ema[9][j] if deviated else ema[21 if exit_id != "X2" else 10][j]
                if C[j] < line:
                    trail = "TRAIL_EMA9" if deviated else ("TRAIL_EMA10" if exit_id == "X2" else "TRAIL_EMA21")
            elif exit_id == "X4" and hit2r_j is not None and j >= 5 and C[j] < L[j - 5:j].min():
                trail = "TRAIL_LOW5"
            if trail:
                nxt = ("ALL", trail)
        if nxt is not None:
            if pending is not None and pending[0] == "ALL":
                nxt = pending
            pending = nxt
        if hit2r_j is not None and j >= hit2r_j:
            stop = max(stop, breakeven)        # 停利當日收盤後生效（下一日起）
        j += 1
    status = "CLOSED" if rem <= 1e-12 else "OPEN_END"
    if status == "OPEN_END":
        last = n - 1
        fills.append((last, rem, float(C[last]), "OPEN_END"))
    return {"fills": fills, "status": status, "hit2r_j": hit2r_j, "last_j": fills[-1][0]}


def net_result(entry: float, fills, R: float, cost: Costs) -> tuple[float, float]:
    """回傳 (淨報酬率, 淨 R)。成本：買入手續費＋滑價、賣出手續費＋稅＋滑價。"""
    buy = entry * (1 + cost.fee + cost.slip)
    got = sum(f * p * (1 - cost.fee - cost.tax - cost.slip) for _, f, p, _ in fills)
    return got / buy - 1, (got - buy) / R if R > 0 else math.nan
