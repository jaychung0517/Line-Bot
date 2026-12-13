"""台股大盤研究第六輪：B＋I＋底部加碼合併（規格 2026-12-03-index-round6-design）。

B 持有時：曝險 ＝ max(I 波動加碼的曝險, 底部加碼期間的曝險)；B 出場全部出場。
不融資版：0050 ＝ 2 − 曝險、正 2 ＝ 曝險 − 1。
融資保留現金版：部位大小與不融資版相同，但正 2 用融資買（自備 4 成），省下的本金留現金（＝ 0.6 ×正 2）。
"""
import numpy as np
import pandas as pd

from research_index.margin import MarginTerms
from research_index.strategies4 import b_lever_vol, exposure_of
from research_index.strategies5 import _b_state, _flags, bottom_episodes


def combined_exposure(f, kind="dd", x=25, bottom_lever=1.8, target=20.0, cap=1.5):
    e_i = exposure_of(b_lever_vol(f, target, cap)[0])
    b = _b_state(f)
    on = bottom_episodes(f, kind, x) & b
    return np.where(on, np.maximum(e_i, bottom_lever), e_i)


def combined_switch(f, **kw):
    e = combined_exposure(f, **kw)
    wl2 = np.clip(e - 1, 0, 1)
    w50 = np.where(e > 1, 2 - e, e)
    t = pd.DataFrame({"w_50": w50, "w_l2": wl2, "w_cash": 1 - w50 - wl2, "w_tx": 0.0})
    return t, _flags(e)


def combined_margin_cash(f, fund=MarginTerms().fund, **kw):
    """0050 ＝ 2 − 曝險、正 2 ＝ 曝險 − 1（同不融資版），正 2 自備 fund、其餘融資，省下的本金放現金。"""
    e = combined_exposure(f, **kw)
    y = np.clip(e - 1, 0, 1)
    base = np.where(e > 1, 2 - e + fund * y, e)
    return pd.DataFrame({"base": base, "y": y}), _flags(e)


def combined_margin(f, y_bottom=1 / 1.4, fund=MarginTerms().fund, kind="dd", x=25, target=20.0, cap=1.5):
    """B＋I＋底部，加碼一律用融資：底部期間融資正 2 ＝ y_bottom（等值版 1/1.4：0050 與正 2 市值相同），
    其餘時間照 I 的曝險以融資補足（y ＝ (曝險 − 1) ÷ (2 − fund)）。"""
    e_i = exposure_of(b_lever_vol(f, target, cap)[0])
    b = _b_state(f)
    on = bottom_episodes(f, kind, x) & b
    y = np.where(on, y_bottom, np.clip((e_i - 1) / (2 - fund), 0, None))
    base = (e_i > 0).astype(float)
    return pd.DataFrame({"base": base, "y": y}), _flags(base) | _flags(y)
