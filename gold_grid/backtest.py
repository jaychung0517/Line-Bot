"""網格／馬丁加碼回測引擎（黃金 1 分 K）。

撮合假設：
- 訊號在 K 棒收盤確認，下一根開盤成交。買在 ask = 中價 + 點差/2，賣在 bid = 中價 − 點差/2。
- 停利、停損以限價成交；如果開盤就跳空越過目標價，以開盤價成交。
- 同一根 K 棒同時碰到停損和停利時，保守假設先碰停損。
- 保證金：每手 100 盎司，保證金 = 手數 × 100 × 價格 ÷ 槓桿。
  K 棒內最差淨值 ÷ 已用保證金 < 強平比例時，以 K 棒內最差價格全部強制平倉。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Literal

import numpy as np
import pandas as pd

from .data import session_labels
from .indicator import IndicatorParams, compute_signals

CONTRACT = 100.0  # 每手盎司數


@dataclass
class BacktestConfig:
    initial_equity: float = 1000.0
    base_lot: float = 0.01
    lot_multiplier: float = 1.0          # 第 k 層手數 = base_lot × multiplier^(k-1)
    lot_schedule: tuple[float, ...] | None = None  # 指定每層手數（倍數，以 base_lot 為單位），優先於 multiplier
    max_layers: int = 0                  # 0 = 不限層數
    exit_mode: Literal["line", "basket_usd"] = "line"
    basket_target_usd: float = 6.0       # basket_usd 模式：每 0.01 起始手的整組淨利目標
    basket_stop_usd: float = 0.0         # 每 0.01 起始手的整組停損（正數，0 = 不設）
    spread: float = 0.30                 # 美元
    slippage: float = 0.0                # 美元，進出場各一次
    commission_per_lot: float = 0.0      # 每手來回手續費（美元）
    leverage: float = 500.0
    stop_out_level: float = 0.5          # 保證金水位低於 50% 強平
    hedge: bool = True                   # True：多空籃子各自獨立；False：方向翻轉時平掉反向籃子
    min_equity_frac: float = 0.05        # 淨值低於起始的 5% 視為爆倉，停止回測
    trade_hours_utc: tuple[int, int] | None = None  # 只在 [起, 迄) 小時（UTC）交易
    sessions: tuple[str, ...] | None = None  # 只在這些盤交易：asia / europe / us（見 data.session_labels）
    # 盤外怎麼處理（時段 = trade_hours_utc 與 sessions 的交集）：
    #   open_only：盤外不開新籃子，已開的籃子照常加碼、出場
    #   no_add：盤外不開新籃子也不加碼，已開的籃子照常出場
    #   flatten：盤外不開新籃子也不加碼，時段最後一根收盤時全部平倉
    session_mode: Literal["open_only", "no_add", "flatten"] = "open_only"
    indicator: IndicatorParams = field(default_factory=IndicatorParams)


@dataclass
class _Basket:
    side: int
    lots: list = field(default_factory=list)
    prices: list = field(default_factory=list)
    open_i: int = -1
    tp_line: float = np.nan
    mae: float = 0.0  # 最大浮虧（負數，美元）
    total_lots: float = 0.0
    _lp: float = 0.0  # Σ 手數 × 進場價

    def add(self, lot: float, px: float) -> None:
        self.lots.append(lot); self.prices.append(px)
        self.total_lots += lot; self._lp += lot * px

    def pnl_at(self, px: float) -> float:
        return self.side * CONTRACT * (self.total_lots * px - self._lp)

    def price_for_pnl(self, target: float) -> float:
        """整組淨損益等於 target 時的出場價。"""
        return self._lp / self.total_lots + self.side * target / (CONTRACT * self.total_lots)


def _layer_lot(cfg: BacktestConfig, layer: int) -> float:
    """第 layer 層手數，四捨五入到 0.01 手（券商最小單位）。"""
    if cfg.lot_schedule:
        mult = cfg.lot_schedule[min(layer - 1, len(cfg.lot_schedule) - 1)]
    else:
        mult = cfg.lot_multiplier ** (layer - 1)
    steps = int(np.floor(cfg.base_lot * mult / 0.01 + 0.5 + 1e-9))
    return max(steps, 1) * 0.01


@dataclass
class BacktestResult:
    config: BacktestConfig
    equity: pd.Series          # 每根收盤淨值
    worst_equity: pd.Series    # 每根 K 棒內最差淨值
    baskets: pd.DataFrame
    trades: pd.DataFrame
    blown_at: pd.Timestamp | None
    stop_outs: int

    def summary(self) -> dict:
        eq = self.equity
        init = self.config.initial_equity
        peak = eq.cummax()
        dd = (eq - peak) / peak
        wpeak = np.maximum.accumulate(eq.to_numpy())
        wdd = (self.worst_equity.to_numpy() - wpeak) / wpeak
        b = self.baskets
        daily = eq.resample("1D").last().dropna()
        dret = daily.pct_change().dropna()
        out = {
            "期間": f"{eq.index[0]:%Y-%m-%d} ~ {eq.index[-1]:%Y-%m-%d}",
            "起始資金": init,
            "期末淨值": round(float(eq.iloc[-1]), 2),
            "總報酬%": round((float(eq.iloc[-1]) / init - 1) * 100, 2),
            "最大回撤%(收盤)": round(float(dd.min()) * 100, 2),
            "最大回撤%(K棒內最差)": round(float(wdd.min()) * 100, 2),
            "爆倉時間": str(self.blown_at) if self.blown_at is not None else "",
            "強平次數": self.stop_outs,
            "整組數": int(len(b)),
            "整組勝率%": round(float((b.pnl > 0).mean()) * 100, 2) if len(b) else 0.0,
            "平均獲利/組": round(float(b.pnl[b.pnl > 0].mean()), 2) if (b.pnl > 0).any() else 0.0,
            "平均虧損/組": round(float(b.pnl[b.pnl <= 0].mean()), 2) if (b.pnl <= 0).any() else 0.0,
            "獲利因子": round(float(b.pnl[b.pnl > 0].sum() / -b.pnl[b.pnl < 0].sum()), 2)
            if (b.pnl < 0).any() else float("inf"),
            "最多層數": int(b.layers.max()) if len(b) else 0,
            "最大單組手數": round(float(b.lots.max()), 2) if len(b) else 0.0,
            "最大單組浮虧": round(float(b.mae.min()), 2) if len(b) else 0.0,
            "日報酬夏普(年化)": round(float(dret.mean() / dret.std() * np.sqrt(252)), 2) if dret.std() > 0 else 0.0,
        }
        return out


def run_backtest(bars: pd.DataFrame, cfg: BacktestConfig = BacktestConfig(),
                 signals: pd.DataFrame | None = None) -> BacktestResult:
    if signals is None:
        signals = compute_signals(bars, cfg.indicator)
    o = bars["open"].to_numpy(); h = bars["high"].to_numpy()
    l = bars["low"].to_numpy(); c = bars["close"].to_numpy()
    idx = bars.index
    sig = signals["signal"].to_numpy(); tpl = signals["tp_line"].to_numpy()
    flip = signals["is_flip"].to_numpy()
    half = cfg.spread / 2
    scale = cfg.base_lot / 0.01
    in_hours = np.ones(len(bars), dtype=bool)
    if cfg.trade_hours_utc:
        h0, h1 = cfg.trade_hours_utc
        hrs = idx.hour.to_numpy()
        in_hours &= ((hrs >= h0) & (hrs < h1)) if h0 < h1 else ((hrs >= h0) | (hrs < h1))
    if cfg.sessions:
        in_hours &= np.isin(session_labels(idx), list(cfg.sessions))
    gate_adds = cfg.session_mode in ("no_add", "flatten")
    flatten = cfg.session_mode == "flatten"
    target = cfg.basket_target_usd * scale
    bstop = cfg.basket_stop_usd * scale

    equity_closed = cfg.initial_equity
    baskets: dict[int, _Basket | None] = {1: None, -1: None}
    pending: list[tuple[str, int]] = []  # ("open", side) / ("close", side)，下一根開盤執行
    pending_tp: dict[int, float] = {}
    trades, closed_baskets = [], []
    eq_close = np.full(len(bars), np.nan); eq_worst = np.full(len(bars), np.nan)
    blown_at, stop_outs = None, 0

    def close_basket(side: int, px_mid: float, i: int, reason: str, px_is_exec: bool = False):
        nonlocal equity_closed
        b = baskets[side]
        if b is None:
            return
        exec_px = px_mid if px_is_exec else px_mid - side * (half + cfg.slippage)
        pnl = b.pnl_at(exec_px) - cfg.commission_per_lot * b.total_lots
        equity_closed += pnl
        for lot, p in zip(b.lots, b.prices):
            trades.append((side, lot, idx[b.open_i], p, idx[i], exec_px,
                           side * CONTRACT * lot * (exec_px - p) - cfg.commission_per_lot * lot))
        closed_baskets.append((side, idx[b.open_i], idx[i], len(b.lots), b.total_lots,
                               pnl, min(b.mae, pnl), reason))
        baskets[side] = None

    for i in range(len(bars)):
        # 1) 開盤：執行上一根收盤產生的指令
        for action, side in pending:
            if action == "close":
                close_basket(side, o[i], i, "reverse")
            else:
                b = baskets[side]
                if b is None:
                    b = baskets[side] = _Basket(side=side, open_i=i)
                layer = len(b.lots) + 1
                if cfg.max_layers and layer > cfg.max_layers:
                    continue
                b.add(_layer_lot(cfg, layer), o[i] + side * (half + cfg.slippage))
                b.tp_line = pending_tp[side]
        pending = []

        # 2) K 棒內：先檢查停損，再檢查停利
        for side in (1, -1):
            b = baskets[side]
            if b is None:
                continue
            adverse = (l[i] - half) if side == 1 else (h[i] + half)   # 可平倉的最差價
            favor = (h[i] - half) if side == 1 else (l[i] + half)
            open_exec = o[i] - side * half
            b.mae = min(b.mae, b.pnl_at(adverse))
            if bstop > 0 and b.pnl_at(adverse) <= -bstop:
                stop_px = b.price_for_pnl(-bstop)
                fill = stop_px if side * (open_exec - stop_px) > 0 else open_exec
                close_basket(side, fill, i, "basket_stop", px_is_exec=True)
                continue
            if cfg.exit_mode == "line":
                tp = b.tp_line
            else:
                tp = b.price_for_pnl(target + cfg.commission_per_lot * b.total_lots)
            if not np.isnan(tp) and side * (favor - tp) >= 0:
                fill = tp if side * (tp - open_exec) >= 0 else open_exec
                close_basket(side, fill, i, "take_profit", px_is_exec=True)

        # 3) 強平檢查（K 棒內最差情境：多單看最低、空單看最高）
        float_worst = 0.0; margin = 0.0
        for side in (1, -1):
            b = baskets[side]
            if b is not None:
                adverse = (l[i] - half) if side == 1 else (h[i] + half)
                float_worst += b.pnl_at(adverse)
                margin += b.total_lots * CONTRACT * c[i] / cfg.leverage
        worst = equity_closed + float_worst
        if margin > 0 and worst / margin < cfg.stop_out_level:
            stop_outs += 1
            for side in (1, -1):
                if baskets[side] is not None:
                    adverse = (l[i] - half) if side == 1 else (h[i] + half)
                    close_basket(side, adverse, i, "stop_out", px_is_exec=True)
            worst = equity_closed

        # 4) 收盤：記錄淨值、處理新訊號
        float_close = sum(b.pnl_at(c[i] - b.side * half) for b in baskets.values() if b is not None)
        eq_close[i] = equity_closed + float_close
        eq_worst[i] = min(worst, eq_close[i])
        if eq_close[i] < cfg.initial_equity * cfg.min_equity_frac:
            blown_at = idx[i]
            for side in (1, -1):
                if baskets[side] is not None:
                    close_basket(side, c[i], i, "blown")
            eq_close[i] = eq_worst[i] = equity_closed
            break
        if flatten and in_hours[i] and (i + 1 == len(bars) or not in_hours[i + 1]):
            for side in (1, -1):
                if baskets[side] is not None:
                    close_basket(side, c[i], i, "session_end")
            eq_close[i] = equity_closed
            eq_worst[i] = min(eq_worst[i], eq_close[i])
        s = int(sig[i])
        if s != 0 and not in_hours[i] and (baskets[s] is None or gate_adds):
            s = 0
        if flatten and s != 0 and not in_hours[i + 1 if i + 1 < len(bars) else i]:
            s = 0  # 下一根已在盤外，不再進場
        if s != 0 and i + 1 < len(bars):
            if not cfg.hedge and flip[i] and baskets[-s] is not None:
                pending.append(("close", -s))
            pending.append(("open", s))
            pending_tp[s] = tpl[i]
            if baskets[s] is not None:
                baskets[s].tp_line = tpl[i]

    n = i + 1
    equity = pd.Series(eq_close[:n], index=idx[:n], name="equity")
    worst_eq = pd.Series(eq_worst[:n], index=idx[:n], name="worst_equity")
    bdf = pd.DataFrame(closed_baskets, columns=["side", "open_ts", "close_ts", "layers", "lots", "pnl", "mae", "reason"])
    tdf = pd.DataFrame(trades, columns=["side", "lot", "entry_ts", "entry_px", "exit_ts", "exit_px", "pnl"])
    return BacktestResult(cfg, equity, worst_eq, bdf, tdf, blown_at, stop_outs)


def config_to_dict(cfg: BacktestConfig) -> dict:
    d = asdict(cfg)
    d["indicator"] = asdict(cfg.indicator)
    return d
