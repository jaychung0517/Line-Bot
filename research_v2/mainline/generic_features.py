"""主線 V2 方案 C：不依賴既有型態觀念的通用形狀特徵（規格 §7），全部截至 T 收盤。"""
import numpy as np
import pandas as pd

GENERIC = ([f"ret_{n}" for n in (1, 3, 5, 10, 20, 60)] + ["vol_ratio_10_60", "atr_pct14", "vma_5_20", "vma_20_60"]
           + [f"dist_hi_{n}" for n in (20, 60, 120, 252)] + [f"dist_lo_{n}" for n in (20, 60, 120, 252)]
           + ["ema_gap_5_10", "ema_gap_10_20", "ema_gap_20_60", "up_days10", "avg_body10", "upper_wick10",
              "lower_wick10"])


def generic_features(adj: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """adj：pit_adjusted 輸出（含 volume）；events 需含 row。回傳 events 加 GENERIC 欄（單位 %，次數除外）。"""
    a = adj
    code = a["code"]
    g = lambda s: s.groupby(code, sort=False)
    C = a["a_close_ff"]
    O, H, L = a["a_open"], a["a_high"], a["a_low"]
    f = pd.DataFrame(index=a.index)
    for n in (1, 3, 5, 10, 20, 60):
        f[f"ret_{n}"] = (C / g(C).shift(n) - 1) * 100
    r = g(C).pct_change(fill_method=None)
    sd = lambda n: g(r).transform(lambda s: s.rolling(n, min_periods=n).std())
    f["vol_ratio_10_60"] = sd(10) / sd(60)
    pc = g(C).shift(1)
    tr = pd.concat([H - L, (H - pc).abs(), (L - pc).abs()], axis=1).max(axis=1, skipna=False)
    f["atr_pct14"] = g(tr).transform(lambda s: s.rolling(14, min_periods=14).mean()) / C * 100
    v = a["volume"].astype(float)
    vm = lambda n: g(v).transform(lambda s: s.rolling(n, min_periods=n).mean())
    f["vma_5_20"] = vm(5) / vm(20)
    f["vma_20_60"] = vm(20) / vm(60)
    for n in (20, 60, 120, 252):
        hi = g(H).transform(lambda s: s.rolling(n, min_periods=n // 2).max())
        lo = g(L).transform(lambda s: s.rolling(n, min_periods=n // 2).min())
        f[f"dist_hi_{n}"] = (C / hi - 1) * 100
        f[f"dist_lo_{n}"] = (C / lo - 1) * 100
    f["ema_gap_5_10"] = (a["ema5"] / a["ema10"] - 1) * 100
    f["ema_gap_10_20"] = (a["ema10"] / a["ema20"] - 1) * 100
    f["ema_gap_20_60"] = (a["ema20"] / a["ema60"] - 1) * 100
    roll10 = lambda s: g(s).transform(lambda x: x.rolling(10, min_periods=10).mean())
    f["up_days10"] = roll10((C > pc).astype(float)) * 10
    f["avg_body10"] = roll10((a["a_close"] - O).abs() / C) * 100
    f["upper_wick10"] = roll10((H - np.maximum(O, a["a_close"])) / C) * 100
    f["lower_wick10"] = roll10((np.minimum(O, a["a_close"]) - L) / C) * 100
    out = events.reset_index(drop=True).copy()
    rows = out["row"].to_numpy()
    for k in GENERIC:
        out[k] = f[k].to_numpy()[rows]
    return out
