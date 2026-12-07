"""出場方式 X0–X4（第 6 節）。

價格類條件每日收盤檢查（次日開盤出場）；基本面類在評估日檢查。價格比較一律用還原價（除權息不會誤觸），
目標價在評估日換算成還原價單位保存。

X0  評估日：排名掉出前 3N 名，或 EPS／淨利率轉負
X1  每日：收盤 >= 目標價
X2  評估日：①單月營收年增率連續 2 個月 < 0 ②近 3 月營收年增率 < 0 ③毛利率變化 < -2 個百分點
            ④預估本益比 > 本益比 80 百分位 ⑤預估 EPS <= 0
X3a X2 ＋ 收盤首次達目標價後啟動：自持有期間最高收盤回落 15%
X3b X2 ＋ 收盤首次達目標價後啟動：收盤跌破 60 日均線
X4a X3（樣本內較佳者）＋ 收盤 <= 進場價 × 0.80
X4b X3（同上）＋ 收盤跌破進場前 60 個交易日最低價

x3_keep_valuation_exit：X3／X4 是否保留 X2 的 ④。交接檔字面為保留，但保留時達目標價後下一個評估日多半就因 ④ 出場；
  2026-12-07 與使用者確認改為不保留（config 預設 false）。X2 本身一定保留 ④。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Position:
    sid: str
    j: int                      # 股票欄位索引
    qty: float
    entry_t: int                # 成交日索引
    entry_adj: float            # 成交價（還原價單位，不含成本）
    cost: float                 # 投入現金（含手續費）
    target_adj: float = np.nan
    max_adj_close: float = np.nan
    activated: bool = False
    pre_low_adj: float = np.nan  # 進場前 60 個交易日最低價（還原）
    signal_date: object = None
    log: dict = field(default_factory=dict)


class ExitRule:
    def __init__(self, method: str, xcfg: dict, n_max: int, base_x3: str = "X3a"):
        self.m = method
        self.c = xcfg
        self.n = n_max
        self.base_x3 = base_x3 if method.startswith("X4") else method
        self.keep_val = xcfg.get("x3_keep_valuation_exit", False)

    # ---------------------------------------------------------- 每日（收盤）
    def daily(self, p: Position, adj_close: float, ma60_adj: float) -> str | None:
        if np.isnan(adj_close):
            return None
        p.max_adj_close = adj_close if np.isnan(p.max_adj_close) else max(p.max_adj_close, adj_close)
        hit = not np.isnan(p.target_adj) and adj_close >= p.target_adj
        m = self.m
        if m == "X1":
            return "X1 到目標價" if hit else None
        if m.startswith("X4"):
            if m == "X4a" and adj_close <= p.entry_adj * self.c["x4a_stop"]:
                return "X4a 災難停損"
            if m == "X4b" and not np.isnan(p.pre_low_adj) and adj_close < p.pre_low_adj:
                return "X4b 結構停損"
        if self.base_x3 in ("X3a", "X3b"):
            if hit:
                p.activated = True
            if p.activated:
                if self.base_x3 == "X3a" and adj_close <= p.max_adj_close * (1 - self.c["x3a_trailing_drop"]):
                    return "X3a 移動停利"
                if self.base_x3 == "X3b" and not np.isnan(ma60_adj) and adj_close < ma60_adj:
                    return "X3b 跌破 60 日線"
        return None

    # ---------------------------------------------------------- 評估日
    def on_eval(self, p: Position, row, univ_rank: float) -> str | None:
        """row：該股該評估日指標（可能為 None＝無資料，不出場）。"""
        if row is None:
            return None
        g = lambda k: row.get(k, np.nan) if hasattr(row, "get") else row[k]   # noqa: E731
        lt = lambda k, v: pd.notna(g(k)) and g(k) < v                         # noqa: E731
        m = self.m
        if m == "X0":
            if lt("eps", 1e-12) or lt("ttm_nm", 1e-12):
                return "X0 EPS／淨利率轉負"
            if np.isnan(univ_rank) or univ_rank > self.c["x0_rank_multiple"] * self.n:
                return "X0 排名掉出"
            return None
        if m == "X1":
            return None
        # X2 / X3 / X4
        if pd.notna(g("neg_yoy_streak")) and g("neg_yoy_streak") >= 2:
            return "X2① 單月營收年增連 2 月負"
        if lt("rev3m_yoy", 0):
            return "X2② 近 3 月營收年增率 < 0"
        if lt("gm_chg", self.c["x2_gm_change_max_drop"]):
            return "X2③ 毛利率變化 < -2pp"
        if lt("eps", 1e-12):
            return "X2⑤ 預估 EPS <= 0"
        if (m == "X2" or self.keep_val) and pd.notna(g("fwd_pe")) and pd.notna(g("pe_p80")) and g("fwd_pe") > g("pe_p80"):
            return "X2④ 估值過高"
        return None
