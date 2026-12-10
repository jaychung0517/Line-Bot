"""美股大盤研究：參數化 B＋I＋底部（規格 §7、§8）。

演算法與 index_strategy.compute 相同，只把常數換成參數；Params() 預設值即台股參數（TW），
測試保證 TW 參數下的曝險與 index_strategy.compute 的 expo 完全相同。
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

ASSETS = ("1x", "2x", "3x", "cash")


@dataclass(frozen=True)
class Params:
    ema_b: int = 60
    band: float = 0.02
    vol_n: int = 20
    target: float = 20.0
    cap: float = 1.5
    thresh: float = 0.2
    ema_bull: int = 200
    dd: float = 25.0
    ema_conf: int = 20
    bottom_lever: float = 2.0
    use_i: bool = True
    use_bottom: bool = True
    use_b: bool = True          # False：不看 B，永遠視為持有（修正期也抱著）
    b_out_expo: float = 0.0     # B 出場時的曝險：0＝全現金（台股）、1＝繼續抱 1 倍


TW = Params()


def exposure(close, p: Params, detail: bool = False):
    c = np.asarray(close, float)
    s = pd.Series(c)
    n = len(c)
    ema_b = s.ewm(span=p.ema_b, adjust=False).mean().to_numpy()
    ema_bull = s.ewm(span=p.ema_bull, adjust=False).mean().to_numpy()
    ema_conf = s.ewm(span=p.ema_conf, adjust=False).mean().to_numpy()
    vol = (s.pct_change().rolling(p.vol_n).std() * np.sqrt(252) * 100).to_numpy()
    hi = s.rolling(252, min_periods=1).max().to_numpy()

    b = np.empty(n, bool)
    cur = c[0] > ema_b[0]
    for i in range(n):
        if cur and c[i] < ema_b[i] * (1 - p.band):
            cur = False
        elif not cur and c[i] > ema_b[i] * (1 + p.band):
            cur = True
        b[i] = cur or not p.use_b
    bull = c > ema_bull
    if p.use_i:
        want = np.where(np.isfinite(vol) & (vol > 0), p.target / np.where(vol > 0, vol, np.nan), 1.0)
        want = np.clip(np.where(np.isfinite(want), want, 1.0), 1.0, p.cap)
    else:
        want = np.ones(n)
    e_i = np.empty(n)
    cur_e = 1.0
    for i in range(n):
        goal = p.b_out_expo if not b[i] else (want[i] if bull[i] else 1.0)
        regime = i > 0 and (b[i] != b[i - 1] or bull[i] != bull[i - 1])
        if regime or abs(goal - cur_e) >= p.thresh - 1e-12:
            cur_e = goal
        e_i[i] = cur_e

    on_a = np.zeros(n, bool)
    if p.use_bottom:
        armed = inpos = False
        low = peak = np.nan
        for i in range(n):
            if inpos:
                if c[i] >= peak or c[i] < low:
                    inpos = armed = False
            elif armed:
                low = min(low, c[i])
                if c[i] > ema_conf[i]:
                    inpos, peak = True, hi[i]
            if not inpos and not armed and c[i] <= hi[i] * (1 - p.dd / 100):
                armed, low = True, c[i]
            on_a[i] = inpos
    on = on_a & b
    expo = np.where(on, np.maximum(e_i, p.bottom_lever), e_i)
    return (expo, on) if detail else expo


def to_weights(e, max_lever: int) -> pd.DataFrame:
    e = np.asarray(e, float)
    if (e > max_lever + 1e-12).any():
        raise ValueError(f"曝險 {e.max():.3f} 超過上限 {max_lever}")
    w1 = np.where(e <= 1, e, np.where(e <= 2, 2 - e, 0.0))
    w2 = np.where((e > 1) & (e <= 2), e - 1, np.where(e > 2, 3 - e, 0.0))
    w3 = np.where(e > 2, e - 2, 0.0)
    return pd.DataFrame({"w_1x": w1, "w_2x": w2, "w_3x": w3, "w_cash": 1 - w1 - w2 - w3})


def to_weights_1x3x(e) -> pd.DataFrame:
    """曝險只用 1 倍＋3 倍湊：E ≤ 1 → 1 倍 ＝ E、其餘現金；E 介於 1～3 → 3 倍 ＝ (E−1)/2、1 倍 ＝ 1 − 3 倍。"""
    e = np.asarray(e, float)
    if (e > 3 + 1e-12).any():
        raise ValueError(f"曝險 {e.max():.3f} 超過上限 3")
    w3 = np.where(e > 1, (e - 1) / 2, 0.0)
    w1 = np.where(e > 1, 1 - w3, e)
    return pd.DataFrame({"w_1x": w1, "w_2x": 0.0, "w_3x": w3, "w_cash": 1 - w1 - w3})


def trades(e) -> np.ndarray:
    e = np.asarray(e, float)
    return np.r_[False, np.abs(np.diff(e)) > 1e-12]
