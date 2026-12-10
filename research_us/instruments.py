"""美股大盤研究：各標的日報酬（規格 §5）。

r_1x   代表 ETF（SPY／QQQ）含息還原報酬，股息部分扣 30% 預扣稅（股息＝還原比率單日跳升 > 0.1% 的日子）
r_2x   2 倍：上市後用實際還原報酬；上市前（含上市第一天）模擬：
r_3x   L × 含息報酬（未扣預扣稅）− (L−1)(DTB3＋利差)/252 − 0.91%/252
r_cash max(DTB3 − 0.5, 0)/252
利率與利差單位為年利率 %。
"""
import numpy as np
import pandas as pd

WITHHOLD = 0.30
FEE_LEV = 0.0091
CASH_HAIRCUT = 0.5
SPREAD0 = 0.5
DIV_MIN = 0.001    # 0.1%：收盤與還原價各自四捨五入到小數 2 位的雜訊遠小於此
SPREADS = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5)


def _actual(level: pd.Series) -> pd.Series:
    """實際序列的日報酬；前一日沒有值的日子為 NaN（同 research_index.instruments._actual）。"""
    return level.pct_change(fill_method=None).where(level.shift().notna())


def _spread(spread, lev):
    return spread[lev] if isinstance(spread, dict) else spread


def _sim(df: pd.DataFrame, lev: int, spread) -> pd.Series:
    r_tr = _actual(df["etf_adj"])
    return lev * r_tr - (lev - 1) * (df["rate"] + _spread(spread, lev)) / 100 / 252 - FEE_LEV / 252


def daily_returns(df: pd.DataFrame, spread=SPREAD0) -> pd.DataFrame:
    r_tr = _actual(df["etf_adj"])
    jump = _actual(df["etf_adj"] / df["etf_close"])          # 除息日還原比率跳升 ≈ 股息殖利率
    div = jump.where(jump > DIV_MIN, 0.0)                     # 小於門檻視為四捨五入雜訊
    out = pd.DataFrame({"date": df["date"], "close": df["sig_close"].astype(float),
                        "r_1x": r_tr - WITHHOLD * div})
    for lev in (2, 3):
        act = _actual(df[f"l{lev}_adj"])
        out[f"r_{lev}x"] = act.where(act.notna(), _sim(df, lev, spread))
        out[f"src_{lev}x"] = np.where(act.notna(), "actual", "sim")
    out["r_cash"] = np.maximum(df["rate"] - CASH_HAIRCUT, 0) / 100 / 252
    out = out.iloc[1:].reset_index(drop=True)
    out.attrs = dict(df.attrs)
    return out


def sim_error(df: pd.DataFrame, spread) -> pd.DataFrame:
    """上市後重疊期：實際 vs 模擬的年度報酬（%）。上市第一年只算上市後的日子。"""
    rows = []
    for lev in (2, 3):
        act = _actual(df[f"l{lev}_adj"])
        sim = _sim(df, lev, spread)
        m = act.notna() & sim.notna()
        g = pd.DataFrame({"y": df.loc[m, "date"].str[:4], "a": act[m], "s": sim[m]}).groupby("y")
        for y, x in g:
            rows.append({"標的": f"{lev}倍", "年": y, "實際%": (np.prod(1 + x["a"]) - 1) * 100,
                         "模擬%": (np.prod(1 + x["s"]) - 1) * 100})
    out = pd.DataFrame(rows, columns=["標的", "年", "實際%", "模擬%"])
    out["差%"] = out["實際%"] - out["模擬%"]
    return out


def rmse(err: pd.DataFrame) -> dict[str, float]:
    return {k: float(np.sqrt((g["差%"] ** 2).mean())) for k, g in err.groupby("標的")}


def calibrate(df: pd.DataFrame) -> dict[int, float]:
    best = {}
    for lev in (2, 3):
        scores = {s: rmse(sim_error(df, {2: s, 3: s}))[f"{lev}倍"] for s in SPREADS}
        best[lev] = min(scores, key=scores.get)
    return best
