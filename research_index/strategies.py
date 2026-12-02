"""台股大盤研究：7 種做法的目標權重與交易日（規格 §3）。

所有函式輸入 frame（date, taiex_close），回傳 (target, trade)：target 欄 w_50, w_l2, w_cash, w_tx，
trade[t] 為 T 日收盤決定要調整（引擎在 T+1 收盤成交）。訊號一律只用當日以前的加權指數收盤。
"""
import numpy as np
import pandas as pd

TRIGGERS = [("ret20", -5), ("ret20", -7), ("ret20", -10), ("dev60", -5), ("dev60", -8)]
FRACS = [0.3, 0.5, 1.0]
EXITS = ["ema20", "ema60", "dev60_p5"]


def indicators(f: pd.DataFrame) -> pd.DataFrame:
    c = f["taiex_close"].astype(float)
    out = pd.DataFrame({"close": c})
    for n in (20, 60, 200):
        out[f"ema{n}"] = c.ewm(span=n, adjust=False).mean()
    out["ret20"] = (c / c.shift(20) - 1) * 100
    out["dev60"] = (c / out["ema60"] - 1) * 100
    out["vol20"] = c.pct_change().rolling(20).std() * np.sqrt(252) * 100
    return out


def _weights(n, w50=1.0, wl2=0.0, wcash=0.0, wtx=0.0):
    return pd.DataFrame({"w_50": np.full(n, w50), "w_l2": np.full(n, wl2), "w_cash": np.full(n, wcash),
                         "w_tx": np.full(n, wtx)})


def _trades(t: pd.DataFrame) -> np.ndarray:
    ch = np.array((t.diff().abs().sum(axis=1) > 1e-12).to_numpy(), dtype=bool)
    ch[0] = False
    return ch


def buy_hold(f, asset="50"):
    n = len(f)
    t = _weights(n, w50=1.0 if asset == "50" else 0.0, wl2=1.0 if asset == "l2" else 0.0)
    return t, np.zeros(n, bool)


def switch(f, trigger=("ret20", -5), frac=0.5, exit="ema20", protect=0.10, vehicle="l2"):
    """使用者的切換法：平常 100% 0050；觸發時把 frac 轉成正 2（或期貨等效：frac 現金當保證金、2×frac 名目），
    轉回條件或「轉換後加權指數再跌 protect」時轉回 0050。條件持續成立期間出場後不馬上再進場（需先解除再觸發）。"""
    ind = indicators(f)
    key, thr = trigger
    trig = (ind[key] <= thr).to_numpy()
    c = ind["close"].to_numpy()
    ex = {"ema20": c > ind["ema20"].to_numpy(), "ema60": c > ind["ema60"].to_numpy(),
          "dev60_p5": ind["dev60"].to_numpy() >= 5}[exit]
    n = len(f)
    t = _weights(n)
    state, armed, level = False, True, None
    for i in range(n):
        if not state:
            if not trig[i]:
                armed = True
            if armed and trig[i]:
                state, armed, level = True, False, c[i]
        else:
            if ex[i] or (protect and c[i] <= level * (1 - protect)):
                state = False
        if state:
            if vehicle == "l2":
                t.loc[i, ["w_50", "w_l2"]] = [1 - frac, frac]
            else:
                t.loc[i, ["w_50", "w_cash", "w_tx"]] = [1 - frac, frac, 2 * frac]
    return t, _trades(t)


def mix_monthly(f, l2_share=0.3):
    n = len(f)
    t = _weights(n, w50=1 - l2_share, wl2=l2_share)
    d = f["date"].astype(str)
    return t, (d.str[:7] != d.shift(-1).str[:7]).to_numpy()


def trend_filter(f, below_w=0.0, ema=200):
    ind = indicators(f)
    above = (ind["close"] > ind[f"ema{ema}"]).to_numpy()
    n = len(f)
    t = _weights(n)
    t.loc[~above, ["w_50", "w_cash"]] = [below_w, 1 - below_w]
    return t, _trades(t)


def vol_target(f, target=20.0, every=5, cap=2.0):
    """曝險 = 目標波動 ÷ 加權指數近 20 日年化波動（上限 cap）；≤1 用 0050＋現金，>1 用 0050＋正 2。每 every 日調整。"""
    ind = indicators(f)
    e = (target / ind["vol20"]).clip(0, cap).fillna(1.0).to_numpy()
    n = len(f)
    t = _weights(n)
    trade = np.zeros(n, bool)
    cur = 1.0
    for i in range(n):
        if i % every == 0 and i > 0:
            cur = e[i]
            trade[i] = True
        if cur <= 1:
            t.loc[i, ["w_50", "w_l2", "w_cash"]] = [cur, 0.0, 1 - cur]
        else:
            t.loc[i, ["w_50", "w_l2", "w_cash"]] = [2 - cur, cur - 1, 0.0]
    return t, trade
