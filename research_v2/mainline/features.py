"""主線 V2：個股型態、位階與大盤狀態特徵（規格 §4.2、§4.3）。

時點：型態以 T−1 為最後一根；`_tm1` 欄截至 T−1；`_t` 欄截至 T 收盤；gap_t1 是 T+1 開盤才知道。
價格：全期向後還原（官方除權息／減資係數）。比率型特徵與基準日無關，因此與「只還原 ≤T 事件」等價。
有旗標的列（零價、OHLC 矛盾、不合升降單位、興櫃、無成交、漲跌幅超限）價格視為缺值，不參與高低點。
EMA 以向前補值後的收盤計算（ewm span=n, adjust=False）。
"""
import numpy as np
import pandas as pd

BAD = ["F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC", "F_OFF_TICK", "F_EMERGING", "F_LIMIT"]
PATTERNS = ["low_base", "spring_reclaim", "bullish_fvg", "prior_20d_breakout", "prior_52w_breakout",
            "breakout_momentum", "support_resistance_flip", "ath"]


def pit_adjusted(panel: pd.DataFrame) -> pd.DataFrame:
    """加 a_open/a_high/a_low/a_close（向後還原，壞列為 NaN）與 a_close_ff、ema5/10/20/21/23/60。"""
    p = panel
    logf = np.log(p["factor"].to_numpy(float))
    cum = pd.Series(logf).groupby(p["code"].to_numpy()).cumsum()
    last = cum.groupby(p["code"].to_numpy()).transform("last")
    mult = np.exp(last - cum).to_numpy()
    bad = p[[c for c in BAD if c in p.columns]].any(axis=1).to_numpy()
    out = p.copy()
    for k in ("open", "high", "low", "close"):
        x = p[k].to_numpy(float) * mult
        x[bad | (p[k].to_numpy(float) <= 0)] = np.nan
        out["a_" + k] = x
    g = out.groupby("code", sort=False)
    out["a_close_ff"] = g["a_close"].ffill()
    for n in (5, 10, 20, 21, 23, 60):
        out[f"ema{n}"] = out.groupby("code", sort=False)["a_close_ff"].transform(
            lambda s, n=n: s.ewm(span=n, adjust=False).mean())
    return out


def _roll(g, col, n, fn, minp=None):
    """長視窗容忍個別資料問題列：有效列 ≥ 90% 即計算。"""
    minp = minp or int(np.ceil(0.9 * n))
    return g[col].transform(lambda s: getattr(s.rolling(n, min_periods=minp), fn)())


def _bar_level(a: pd.DataFrame) -> pd.DataFrame:
    """每一列 k 視為「T−1」或「T」時的值。"""
    g = a.groupby("code", sort=False)
    O, H, L, C = (a["a_" + k] for k in ("open", "high", "low", "close"))
    f = pd.DataFrame(index=a.index)
    sh = lambda s, k=1: s.groupby(a["code"]).shift(k)
    # 位階／均線
    for n in (20, 21, 23):
        f[f"dev_ema{n}"] = (a["a_close_ff"] / a[f"ema{n}"] - 1) * 100
    f["ema20_slope5"] = (a["ema20"] / sh(a["ema20"], 5) - 1) * 100
    hi252 = _roll(g, "a_high", 252, "max", 126)
    lo252 = _roll(g, "a_low", 252, "min", 126)
    f["pos252"] = ((a["a_close_ff"] - lo252) / (hi252 - lo252) * 100).clip(0, 100)
    # K 棒
    rng = H - L
    f["t_ret"] = (C / sh(a["a_close_ff"]) - 1) * 100
    f["t_body_ratio"] = ((C - O) / rng).where(rng > 0, 0.0)
    f["t_close_pos"] = ((C - L) / rng).where(rng > 0, 0.5)
    # 型態（k 為 T−1）
    hi_prev20 = sh(_roll(g, "a_high", 20, "max"))          # k−20..k−1
    lo_prev20 = sh(_roll(g, "a_low", 20, "min"))
    rng20 = (_roll(g, "a_high", 20, "max") - _roll(g, "a_low", 20, "min")) / _roll(g, "a_low", 20, "min")
    hi120, lo120 = _roll(g, "a_high", 120, "max"), _roll(g, "a_low", 120, "min")
    ma20 = _roll(g, "a_close", 20, "mean")
    ma60 = _roll(g, "a_close", 60, "mean")
    f["low_base"] = (rng20 <= 0.12) & ((C - lo120) / (hi120 - lo120) <= 0.35) & (C <= 1.05 * ma60)
    f["spring_reclaim"] = (L < lo_prev20) & (C > lo_prev20) & (C > O)
    f["bullish_fvg"] = L > sh(H, 2) * 1.0025
    f["prior_20d_breakout"] = C > hi_prev20
    f["prior_52w_breakout"] = C > sh(_roll(g, "a_high", 252, "max"))
    f["breakout_momentum"] = (C > ma20) & (ma20 > ma60) & (C / sh(C, 5) - 1).between(0.04, 0.12)
    res = sh(hi_prev20)                                     # T−2 突破的壓力：k−21..k−2 最高
    f["support_resistance_flip"] = (sh(C) > res) & ((L / res - 1).abs() <= 0.01) & (C >= res)
    cummax_prev = sh(g["a_high"].cummax())
    pos = g.cumcount()
    f["ath"] = (C > cummax_prev) & (pos >= 500)
    for k in PATTERNS:
        f[k] = f[k].fillna(False).astype(bool)
    return f


def stock_features(adj: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """events 需含 row（panel 列號，≥1 且 row−1 同股）。回傳 events 加上特徵欄。"""
    f = _bar_level(adj)
    r = events["row"].to_numpy()
    out = events.reset_index(drop=True).copy()
    for k in ("dev_ema20", "dev_ema21", "dev_ema23", "ema20_slope5", "pos252"):
        out[k + "_t"] = f[k].to_numpy()[r]
        out[k + "_tm1"] = f[k].to_numpy()[r - 1]
    for k in ("t_ret", "t_body_ratio", "t_close_pos"):
        out[k] = f[k].to_numpy()[r]
    for k in PATTERNS:
        out[k] = f[k].to_numpy()[r - 1]
    out["pattern_none"] = ~out[PATTERNS].any(axis=1)
    o1 = adj["a_open"].to_numpy()
    c0 = adj["a_close"].to_numpy()
    nxt = np.minimum(r + 1, len(adj) - 1)
    same = adj["code"].to_numpy()[nxt] == adj["code"].to_numpy()[r]
    out["gap_t1"] = np.where(same & (r + 1 < len(adj)), (o1[nxt] / c0[r] - 1) * 100, np.nan)
    return out


def market_features(taiex: pd.DataFrame) -> pd.DataFrame:
    """taiex：date, close（價格指數）。回傳以 date（=T）為鍵的 _t 與 _tm1 欄。"""
    t = taiex.sort_values("date").reset_index(drop=True)
    c = t["close"].astype(float)
    f = pd.DataFrame({"date": t["date"]})
    for n in (20, 21, 23):
        e = c.ewm(span=n, adjust=False).mean()
        f[f"mkt_dev_ema{n}"] = (c / e - 1) * 100
        if n == 20:
            f["mkt_slope5"] = (e / e.shift(5) - 1) * 100
    f["mkt_regime"] = np.select([(f["mkt_dev_ema20"] > 0) & (f["mkt_slope5"] > 0),
                                 (f["mkt_dev_ema20"] < 0) & (f["mkt_slope5"] < 0)], ["bull", "bear"], "range")
    f["mkt_ret20"] = (c / c.shift(20) - 1) * 100
    cols = [k for k in f.columns if k != "date"]
    out = pd.DataFrame({"date": f["date"]})
    for k in cols:
        out[k + "_t"] = f[k]
        out[k + "_tm1"] = f[k].shift(1)
    return out


def _cut(x, edges, labels):
    return pd.cut(x, edges, labels=labels, right=True).astype(object).fillna("NA")


def bucketize(df: pd.DataFrame) -> pd.DataFrame:
    """依規格 §4.3 分段點加 *_b 欄。"""
    out = df.copy()
    inf = np.inf
    dev = ([-inf, -5, 0, 5, 10, inf], ["<=-5", "-5~0", "0~5", "5~10", ">10"])
    for n in (20, 21, 23):
        for s in ("t", "tm1"):
            out[f"dev_ema{n}_{s}_b"] = _cut(out[f"dev_ema{n}_{s}"], *dev)
    for s in ("t", "tm1"):
        out[f"pos252_{s}_b"] = _cut(out[f"pos252_{s}"], [-inf, 20, 35, 50, 80, inf],
                                     ["0-20", "20-35", "35-50", "50-80", "80-100"])
        out[f"ema20_slope5_{s}_b"] = _cut(out[f"ema20_slope5_{s}"], [-inf, -2, 0, 2, inf],
                                          ["<=-2", "-2~0", "0~2", ">2"])
        if f"mkt_dev_ema20_{s}" in out:
            out[f"mkt_dev_ema20_{s}_b"] = _cut(out[f"mkt_dev_ema20_{s}"], [-inf, -3, 0, 3, inf],
                                               ["<=-3", "-3~0", "0~3", ">3"])
    out["gap_t1_b"] = _cut(out["gap_t1"], [-inf, 0, 1, 3, 5, inf], ["<=0", "0~1", "1~3", "3~5", ">5"])
    return out


def bucketize_r2(df: pd.DataFrame) -> pd.DataFrame:
    """第二輪新因子：固定整數界線（不用全期分位數，避免界線用到未來資料）；缺值為 NA。"""
    out = df.copy()
    inf = np.inf
    spec = {"mkt_ret20_tm1": ([-inf, -5, 0, 5, inf], ["<=-5", "-5~0", "0~5", ">5"]),
            "avg_body10": ([-inf, 1.5, 2.5, 4, inf], ["<=1.5", "1.5~2.5", "2.5~4", ">4"]),
            "atr_pct14": ([-inf, 3, 5, 7, inf], ["<=3", "3~5", "5~7", ">7"]),
            "vma_20_60": ([-inf, 0.8, 1.2, 2, inf], ["<=0.8", "0.8~1.2", "1.2~2", ">2"]),
            "ret_5": ([-inf, 0, 5, 10, inf], ["<=0", "0~5", "5~10", ">10"])}
    for col, (edges, labels) in spec.items():
        out[col + "_b"] = _cut(out[col], edges, labels)
    return out
