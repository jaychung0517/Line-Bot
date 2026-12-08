"""GG 波段：選股母體、三種型態、品質分級（規格 §2）。

型態與分級邏輯取自使用者上傳的 swing_gg_screener.py（參數名稱與預設值不變），差異：
  version="v1" 原版：型態、均線、高點都用原始價（規格原文）。
  version="v2" 修正版：(1) 改用還原價；(2) A 型整理區最高價須也是「整理區＋前 40 日」最高價；
                        (3) C 型跳空當日最低價也須高於跳空前一日收盤。
相對強度在全市場排名，由 scan_panel 計算後傳入；大盤、籌碼、注意股都以 T 日（盤後）可得資訊判斷。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

VERSIONS = ("v1", "v2")


@dataclass(frozen=True)
class Params:
    # 選股母體
    min_price: float = 10.0
    min_turnover: float = 1e8
    min_bars: int = 120
    min_rs_pct: float = 80.0
    rs_lookback: int = 60
    max_off_high: float = 0.25
    ema50_slope_lookback: int = 20
    # 觸發 K 棒
    min_clv: float = 0.6
    # A 量縮整理突破
    vcp_lengths: tuple = (10, 15, 20, 30, 40)
    vcp_prior_lookback: int = 40
    vcp_min_prior_run: float = 0.25
    vcp_max_depth: float = 0.25
    vcp_contraction: float = 0.7
    vcp_tight_5d: float = 0.08
    vcp_dry_ratio: float = 0.7
    vcp_trig_vs_vol5: float = 2.0
    vcp_trig_vs_vol50: float = 1.5
    # B 高檔平台
    plat_min_len: int = 3
    plat_max_len: int = 10
    plat_pole_len: int = 15
    plat_min_pole_gain: float = 0.30
    plat_max_range: float = 0.12
    plat_max_retrace: float = 0.5
    plat_dry_ratio: float = 0.6
    plat_trig_vol: float = 1.5
    # C 跳空守缺口
    gap_min_pct: float = 0.03
    gap_vol_vs_vol20: float = 2.0
    gap_min_age: int = 2
    gap_max_age: int = 8
    gap_dry_ratio: float = 0.6
    gap_trig_vol: float = 1.5
    # 分級
    g_dry: float = 0.5
    g_tight: float = 0.05
    g_rs: float = 90.0
    g_near_high: float = 0.95
    g_big_vol: float = 3.0
    grade_aplus: int = 5
    grade_a: int = 3


P = Params()
SCORE_ITEMS = ("極度量縮", "極度收斂", "領漲股", "接近新高", "爆量突破", "大盤順風", "籌碼")


def ema(x: np.ndarray, n: int) -> np.ndarray:
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def build_arrays(d: pd.DataFrame, version: str) -> dict:
    """d：單一股票、已剔除旗標列、依日期排序；需 open/high/low/close、a_open..a_close、volume、money。
    回傳型態判斷用陣列（依版本選原始價或還原價）與交易模擬用的還原價陣列。"""
    if version not in VERSIONS:
        raise ValueError(version)
    pre = "" if version == "v1" else "a_"
    a = {k: d[pre + k].to_numpy(float) for k in ("open", "high", "low", "close")}
    a["volume"] = d["volume"].to_numpy(float)
    a["raw_close"] = d["close"].to_numpy(float)
    C = a["close"]
    a["ema21"], a["ema50"] = ema(C, 21), ema(C, 50)
    a["turnover20"] = pd.Series(d["money"].to_numpy(float)).rolling(20).mean().to_numpy()
    a["high250"] = pd.Series(a["high"]).rolling(250, min_periods=120).max().to_numpy()
    a["mult"] = d["a_close"].to_numpy(float) / d["close"].to_numpy(float)  # 型態價 → 還原價的倍數（v2 為 1）
    if version == "v2":
        a["mult"] = np.ones(len(d))
    return a


def _range_pct(h, l) -> float:
    top = h.max()
    return (top - l.min()) / top if top > 0 else math.inf


def trigger_bar_ok(a, i, p: Params = P) -> bool:
    o, h, l, c = a["open"][i], a["high"][i], a["low"][i], a["close"][i]
    clv = (c - l) / (h - l) if h > l else 1.0
    return c > o and clv >= p.min_clv


def pattern_a_vcp(a, i, p: Params = P, fixed: bool = False):
    H, L, C, V = a["high"], a["low"], a["close"], a["volume"]
    if i < 50:
        return None
    vol5, vol50 = V[i - 5:i].mean(), V[i - 50:i].mean()
    if vol5 <= 0 or vol50 <= 0 or vol5 > p.vcp_dry_ratio * vol50:
        return None
    tight = (H[i - 5:i].max() - L[i - 5:i].min()) / C[i - 1]
    if tight > p.vcp_tight_5d:
        return None
    if V[i] < p.vcp_trig_vs_vol5 * vol5 or V[i] < p.vcp_trig_vs_vol50 * vol50:
        return None
    for n in p.vcp_lengths:
        s = i - n
        if s - p.vcp_prior_lookback < 0:
            continue
        bh = H[s:i].max()
        if _range_pct(H[s:i], L[s:i]) > p.vcp_max_depth:
            continue
        prior_low = L[s - p.vcp_prior_lookback:s].min()
        if prior_low <= 0 or bh / prior_low - 1 < p.vcp_min_prior_run:
            continue
        if fixed and H[s - p.vcp_prior_lookback:s].max() > bh:   # 修正 2：整理區高點須是整段最高
            continue
        half = n // 2
        r1 = _range_pct(H[s:s + half], L[s:s + half])
        r2 = _range_pct(H[s + half:i], L[s + half:i])
        if r2 >= r1 * p.vcp_contraction:
            continue
        if C[i] <= bh:
            continue
        return {"pattern": "A", "pivot": bh, "stop_ref": L[i - 5:i].min(), "base_len": n}
    return None


def pattern_b_platform(a, i, p: Params = P, fixed: bool = False):
    H, L, C, V, E21 = a["high"], a["low"], a["close"], a["volume"], a["ema21"]
    for k in range(p.plat_min_len, p.plat_max_len + 1):
        ps = i - k
        s0 = ps - p.plat_pole_len
        if s0 < 0:
            break
        lo_idx = s0 + int(np.argmin(L[s0:ps]))
        pole_low = L[lo_idx]
        pole_high = H[lo_idx:i].max()
        if pole_low <= 0 or pole_high / pole_low - 1 < p.plat_min_pole_gain:
            continue
        ph, pl = H[ps:i].max(), L[ps:i].min()
        if (ph - pl) / ph > p.plat_max_range:
            continue
        if pl < pole_low + (1 - p.plat_max_retrace) * (pole_high - pole_low):
            continue
        plat_vol, pole_vol = V[ps:i].mean(), V[s0:ps].mean()
        if pole_vol <= 0 or plat_vol > p.plat_dry_ratio * pole_vol:
            continue
        if not np.all(C[ps:i] > E21[ps:i]):
            continue
        if C[i] <= ph or V[i] < p.plat_trig_vol * plat_vol:
            continue
        return {"pattern": "B", "pivot": ph, "stop_ref": pl, "base_len": k}
    return None


def pattern_c_gap(a, i, p: Params = P, fixed: bool = False):
    O, H, L, C, V = a["open"], a["high"], a["low"], a["close"], a["volume"]
    for g in range(i - p.gap_min_age, i - p.gap_max_age - 1, -1):   # 最近的跳空優先
        if g < 21:
            break
        vol20 = V[g - 20:g].mean()
        if vol20 <= 0 or O[g] < C[g - 1] * (1 + p.gap_min_pct) or V[g] < p.gap_vol_vs_vol20 * vol20:
            continue
        if fixed and L[g] <= C[g - 1]:                                # 修正 3：跳空當日就回補不算
            continue
        cons_low = L[g + 1:i].min()
        if cons_low <= C[g - 1]:
            continue
        cons_vol = V[g + 1:i].mean()
        if cons_vol <= 0 or cons_vol > p.gap_dry_ratio * V[g]:
            continue
        pivot = H[g:i].max()
        if C[i] <= pivot or V[i] < p.gap_trig_vol * cons_vol:
            continue
        return {"pattern": "C", "pivot": pivot, "stop_ref": cons_low, "base_len": i - 1 - g}
    return None


PATTERNS = (pattern_a_vcp, pattern_b_platform, pattern_c_gap)


def universe_mask(a, p: Params = P) -> np.ndarray:
    """向量化的母體條件（不含相對強度）＋觸發 K 棒；True 才需要判斷型態。"""
    O, H, L, C = a["open"], a["high"], a["low"], a["close"]
    n = len(C)
    idx = np.arange(n)
    e50_prev = np.full(n, np.nan)
    e50_prev[p.ema50_slope_lookback:] = a["ema50"][:-p.ema50_slope_lookback]
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(H > L, (C - L) / (H - L), 1.0)
        m = ((idx + 1 >= p.min_bars) & (a["raw_close"] >= p.min_price) & (a["turnover20"] >= p.min_turnover)
             & (C > a["ema21"]) & (a["ema21"] > a["ema50"]) & (a["ema50"] > e50_prev)
             & (a["high250"] > 0) & (C >= (1 - p.max_off_high) * a["high250"])
             & (C > O) & (clv >= p.min_clv))
    return m & np.isfinite(C)


def find_pattern(a, i, p: Params = P, fixed: bool = False):
    """依 A→B→C 順序取第一個成立的型態；另回傳所有成立的型態代號。"""
    hits = [fn(a, i, p, fixed) for fn in PATTERNS]
    found = [h for h in hits if h]
    if not found:
        return None, ""
    return found[0], "".join(h["pattern"] for h in found)


def grade(a, i, rs_pct, tailwind, chip, p: Params = P):
    H, L, C, V = a["high"], a["low"], a["close"], a["volume"]
    vol5, vol50 = V[i - 5:i].mean(), V[i - 50:i].mean()
    items = {
        "極度量縮": vol50 > 0 and vol5 <= p.g_dry * vol50,
        "極度收斂": (H[i - 5:i].max() - L[i - 5:i].min()) / C[i - 1] <= p.g_tight,
        "領漲股": rs_pct >= p.g_rs,
        "接近新高": C[i] >= p.g_near_high * a["high250"][i],
        "爆量突破": vol5 > 0 and V[i] >= p.g_big_vol * vol5,
        "大盤順風": bool(tailwind),
        "籌碼": bool(chip),
    }
    score = int(sum(bool(v) for v in items.values()))
    g = "A+" if score >= p.grade_aplus else ("A" if score >= p.grade_a else "B")
    return score, g, {k: bool(v) for k, v in items.items()}


def rs_table(price_by_code: dict[str, tuple[np.ndarray, np.ndarray]], p: Params = P) -> pd.DataFrame:
    """price_by_code：code → (dates, close)。回傳 (date, code) → rs_pct（當日有效股票中的百分位，0–100）。"""
    parts = []
    for code, (dates, c) in price_by_code.items():
        if len(c) <= p.rs_lookback:
            continue
        prev = c[:-p.rs_lookback]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = np.where(prev > 0, c[p.rs_lookback:] / prev - 1, np.nan)
        parts.append(pd.DataFrame({"date": dates[p.rs_lookback:], "code": code, "ret60": r}))
    df = pd.concat(parts, ignore_index=True).dropna(subset=["ret60"])
    df["rs_pct"] = df.groupby("date")["ret60"].rank(pct=True) * 100
    return df[["date", "code", "rs_pct"]]


def market_table(taiex: pd.DataFrame) -> pd.DataFrame:
    """taiex：date, close。回傳 date, market_up（收盤 > EMA21）, tailwind（且 EMA21 高於 5 日前）。"""
    t = taiex.sort_values("date").reset_index(drop=True)
    e = ema(t["close"].to_numpy(float), 21)
    up = t["close"].to_numpy(float) > e
    rising = np.r_[np.zeros(5, bool), e[5:] > e[:-5]]
    return pd.DataFrame({"date": t["date"], "market_up": up, "tailwind": up & rising})


def chip_table(inst: pd.DataFrame) -> pd.DataFrame:
    """inst：date, stock_id, name, buy, sell（FinMind 三大法人）。回傳 (date, code) → chip（外資或投信近 3 日合計買超）。"""
    x = inst[inst["name"].isin(["Foreign_Investor", "Investment_Trust"])].copy()
    x["net"] = x["buy"].astype(float) - x["sell"].astype(float)
    w = x.pivot_table(index=["stock_id", "date"], columns="name", values="net", aggfunc="sum").sort_index()
    out = []
    for col in ("Foreign_Investor", "Investment_Trust"):
        if col in w:
            out.append(w[col].groupby(level=0).transform(lambda s: s.rolling(3, min_periods=3).sum()) > 0)
    flag = out[0] if len(out) == 1 else (out[0] | out[1])
    return flag.rename("chip").reset_index().rename(columns={"stock_id": "code"})


def scan_code(code: str, d: pd.DataFrame, version: str, rs: dict, market: dict, chip: set,
              p: Params = P) -> list[dict]:
    """單一股票全部日期的訊號。rs：date → rs_pct（本股）；market：date → (up, tailwind)；chip：本股買超日期集合。"""
    a = build_arrays(d, version)
    dates = d["date"].to_numpy()
    fixed = version == "v2"
    out = []
    for i in np.flatnonzero(universe_mask(a, p)):
        r = rs.get(dates[i])
        if r is None or not (r >= p.min_rs_pct):
            continue
        sig, also = find_pattern(a, i, p, fixed)
        if sig is None:
            continue
        up, tail = market.get(dates[i], (True, False))
        score, g, items = grade(a, i, r, tail, dates[i] in chip, p)
        m = a["mult"][i]
        out.append({"code": code, "date": dates[i], "version": version, "pattern": sig["pattern"], "also": also,
                    "pivot": sig["pivot"] * m, "stop_ref": sig["stop_ref"] * m, "base_len": sig["base_len"],
                    "close": a["close"][i] * m, "low": a["low"][i] * m, "raw_close": a["raw_close"][i], "rs_pct": r,
                    "market_up": bool(up), "tailwind": bool(tail), "score": score, "grade": g,
                    **{"g_" + k: v for k, v in items.items()}})
    return out
