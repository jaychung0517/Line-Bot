"""台股大盤研究：各標的日報酬（上市前以模擬補齊，規格 §2）。

r_tr   含息報酬指數：2003 起官方加權股價報酬指數；之前 = 價格指數日報酬 + DIV_PRE2003／252（假設）
r_50   0050：上市後實際含息還原報酬；之前 = r_tr − FEE_50／252
r_l2   0050 正 2：上市後實際還原報酬；之前 = 2 × r_tr − L2_DRAG／252。正 2 名義上追蹤台灣 50 兩倍，但主要以台指期達成；
       2014–2026 重疊期比較「2×報酬指數／2×0050／兩者各一」三種模擬，2×報酬指數年度誤差最小（RMSE 8.8 個百分點）
r_tx   台指期近月連續序列（價格報酬，含逆價差收斂；保證金現金另計利率）
r_cash 現金利率 CASH／252
"""
import numpy as np
import pandas as pd

DIV_PRE2003 = 0.034   # 2003–2007 報酬指數與價格指數年差平均（股息殖利率）
FEE_50 = 0.0043       # 0050 內扣費用約 0.43%／年
L2_DRAG = 0.02        # 正 2：管理費約 1.0% ＋ 1 倍借貸資金成本約 1.0%
CASH = 0.01           # 現金年利率假設


def _actual(level: pd.Series) -> pd.Series:
    """實際序列的日報酬；上市前與第一個有值的日子（沒有前一日價）回傳 NaN。
    上市後停牌的日子報酬為 0，復牌日用停牌前最後一個價格計算，不改用模擬報酬。"""
    f = level.ffill()
    return (f / f.shift() - 1).where(f.shift().notna())


def daily_returns(s: pd.DataFrame) -> pd.DataFrame:
    s = s.sort_values("date").reset_index(drop=True)
    r_px = s["taiex_close"].pct_change()
    r_tr_off = _actual(s["tr"])
    r_tr = r_tr_off.where(r_tr_off.notna(), r_px + DIV_PRE2003 / 252)
    sim50 = r_tr - FEE_50 / 252
    a50 = _actual(s["etf50_adj"])
    r50 = a50.where(a50.notna(), sim50)
    siml2 = 2 * r_tr - L2_DRAG / 252
    al2 = _actual(s["l2_adj"])
    tx = s["tx_cont"].ffill()
    out = pd.DataFrame({"date": s["date"], "r_px": r_px, "r_tr": r_tr,
                        "r_50": r50, "src_50": np.where(a50.notna(), "actual", "sim"),
                        "r_l2": al2.where(al2.notna(), siml2), "src_l2": np.where(al2.notna(), "actual", "sim"),
                        "r_tx": tx.pct_change(fill_method=None), "r_cash": CASH / 252,
                        "taiex_close": s["taiex_close"],
                        "tx_roll": (s["tx_contract"].ffill() != s["tx_contract"].ffill().shift()).to_numpy()
                        if "tx_contract" in s else False})
    return out.iloc[1:].fillna({"r_tx": 0.0}).reset_index(drop=True)


def sim_error(s: pd.DataFrame) -> pd.DataFrame:
    """上市後重疊期間：實際 vs 模擬的年度報酬差（百分點）。"""
    r = daily_returns(s)
    r_tr = r["r_tr"]
    rows = []
    for name, act, sim in (("0050", _actual(s["etf50_adj"]).iloc[1:].reset_index(drop=True), r_tr - FEE_50 / 252),
                           ("00631L", _actual(s["l2_adj"]).iloc[1:].reset_index(drop=True), 2 * r_tr - L2_DRAG / 252)):
        m = act.notna()
        g = pd.DataFrame({"y": r.loc[m, "date"].str[:4], "a": act[m], "s": sim[m]}).groupby("y")
        for y, x in g:
            rows.append({"標的": name, "年": y, "實際%": (np.prod(1 + x["a"]) - 1) * 100,
                         "模擬%": (np.prod(1 + x["s"]) - 1) * 100})
    out = pd.DataFrame(rows)
    out["差%"] = out["實際%"] - out["模擬%"]
    return out
