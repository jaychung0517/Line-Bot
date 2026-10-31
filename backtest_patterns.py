"""單檔日 K 前向事件研究：下個交易日開盤進、持有 N 日收盤出。

輸入 CSV: Date, Open, High, Low, Close, Volume (或 FinMind 對應欄位)。
不能藉日K證明盤中限價單成交、止損與停利觸發先後。
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import numpy as np
import pandas as pd
from crt_tbs import CRTConfig, detect_crt_tbs, normalize_ohlcv
from momentum_strategy import detect_momentum


@dataclass(frozen=True)
class BacktestConfig:
    initial_capital: float = 300_000.0
    fee_rate: float = 0.001425      # 牌告單邊費率
    fee_discount: float = 0.28      # 2.8折 => 0.28，非 2.8%
    sell_tax: float = 0.003
    min_broker_fee: float = 0.0  # 實際券商最低手續費請自行設定
    hold_days: int = 5
    non_overlapping: bool = True
    enforce_gap_limit: float | None = None  # 0.035 表示隔日高開超過3.5%不追


def _detect(history: pd.DataFrame, strategy: str, crt: CRTConfig) -> dict:
    if strategy in {"crt_single", "crt_tbs_single"}:
        return detect_crt_tbs(history, mode="single", config=crt)
    if strategy in {"crt_five", "crt_tbs_five"}:
        return detect_crt_tbs(history, mode="five", config=crt)
    if strategy == "momentum":
        return detect_momentum(history)
    raise ValueError(f"未知策略: {strategy}")


def backtest(
    df: pd.DataFrame,
    strategy: str,
    config: BacktestConfig = BacktestConfig(),
    crt_config: CRTConfig = CRTConfig(),
) -> pd.DataFrame:
    data = normalize_ohlcv(df)
    rows: list[dict] = []
    if len(data) < 45 or config.hold_days < 1 or config.initial_capital <= 0:
        return pd.DataFrame()
    earliest = 40
    last_exit = -1
    for i in range(earliest, len(data) - config.hold_days):
        if config.non_overlapping and i <= last_exit:
            continue
        signal = _detect(data.iloc[:i+1], strategy, crt_config)
        if not signal.get("signal"):
            continue
        buy_idx = i + 1
        sell_idx = buy_idx + config.hold_days - 1
        entry = float(data.Open.iloc[buy_idx])
        exit_ = float(data.Close.iloc[sell_idx])
        signal_close = float(data.Close.iloc[i])
        if min(entry, exit_, signal_close) <= 0:
            continue
        if config.enforce_gap_limit is not None and entry / signal_close - 1 > config.enforce_gap_limit:
            continue
        # 假設僅單檔、全額買現股；不含零股或整張委託限制；本金只供 PnL 試算。
        gross_shares = int(config.initial_capital // (entry * (1 + config.fee_rate * config.fee_discount)))
        shares = gross_shares
        if shares < 1:
            continue
        buy_amount = entry * shares
        buy_fee = max(config.min_broker_fee, buy_amount * config.fee_rate * config.fee_discount)
        # 最低手續費可能讓原先計算股數超出本金，需要再調整。
        while shares > 0 and entry * shares + buy_fee > config.initial_capital:
            shares -= 1
            buy_amount = entry * shares
            buy_fee = max(config.min_broker_fee, buy_amount * config.fee_rate * config.fee_discount)
        if shares < 1:
            continue
        sell_amount = exit_ * shares
        sell_fee = max(config.min_broker_fee, sell_amount * config.fee_rate * config.fee_discount)
        tax = sell_amount * config.sell_tax
        pnl = sell_amount - sell_fee - tax - buy_amount - buy_fee
        net_pct = pnl / (buy_amount + buy_fee) * 100
        period_low = float(data.Low.iloc[buy_idx:sell_idx+1].min())
        rows.append({
            "strategy": strategy, "signal_date": data.index[i].date().isoformat(),
            "entry_date": data.index[buy_idx].date().isoformat(),
            "exit_date": data.index[sell_idx].date().isoformat(),
            "signal_score": signal.get("score"), "suggested_stop": signal.get("suggested_stop"),
            "entry": entry, "exit": exit_, "shares": shares,
            "gross_return_pct": (exit_ / entry - 1) * 100,
            "net_return_pct": round(net_pct, 4), "net_pnl_ntd": round(pnl, 2),
            "intrahold_low_pct": round((period_low / entry - 1) * 100, 4),
        })
        if config.non_overlapping:
            last_exit = sell_idx
    return pd.DataFrame(rows)


def summary(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {"count": 0, "win_rate_pct": None, "avg_net_pct": None, "max_drawdown_pct": None}
    series = trades["net_return_pct"].astype(float) / 100
    curve = (1 + series).cumprod()
    peak = curve.cummax().clip(lower=1.0)
    return {
        "count": int(len(series)),
        "win_rate_pct": round(float((series > 0).mean() * 100), 2),
        "avg_net_pct": round(float(series.mean() * 100), 3),
        "median_net_pct": round(float(series.median() * 100), 3),
        "compounded_pct": round(float((curve.iloc[-1] - 1) * 100), 3),
        "max_drawdown_pct": round(float(((curve / peak) - 1).min() * 100), 3),
        "avg_win_pct": round(float(series[series > 0].mean() * 100), 3) if (series > 0).any() else None,
        "avg_loss_pct": round(float(series[series <= 0].mean() * 100), 3) if (series <= 0).any() else None,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True)
    p.add_argument("--strategy", choices=["crt_single", "crt_five", "momentum"], required=True)
    p.add_argument("--hold", type=int, default=5)
    p.add_argument("--capital", type=float, default=300000)
    p.add_argument("--discount", type=float, default=2.8, help="手續費折數，例如 2.8")
    p.add_argument("--tax", type=float, default=0.003)
    p.add_argument("--output", help="可選輸出CSV路徑")
    args = p.parse_args()
    source = pd.read_csv(args.csv)
    cfg = BacktestConfig(initial_capital=args.capital, fee_discount=args.discount/10,
                         sell_tax=args.tax, hold_days=args.hold)
    result = backtest(source, args.strategy, cfg)
    print(summary(result))
    if args.output:
        result.to_csv(args.output, index=False, encoding="utf-8-sig")
    elif not result.empty:
        print(result.tail(20).to_string(index=False))


if __name__ == "__main__":
    main()
