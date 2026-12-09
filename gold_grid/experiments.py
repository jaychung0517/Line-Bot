"""回測實驗與報告產生器。

    python -m gold_grid.experiments

產出（gold_grid/reports/）：
- survival_by_start_month.csv：5 種資金管理 × 每個起始月份，跑到爆倉或資料結束
- edge_sweep.csv：本金設成 100 萬（不會爆倉），單純量每組單的期望值
- equity_curves.html：權益曲線圖
- REPORT.md：彙整表
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import BacktestConfig, run_backtest
from .data import load_bars
from .indicator import compute_signals

REPORT_DIR = Path(__file__).resolve().parent / "reports"
BIG = 1_000_000.0

VARIANTS: dict[str, dict] = {
    "A 指標原樣（每訊號0.01、碰停利線出場）": dict(exit_mode="line"),
    "B 會員做法（加碼×2、整組+6美元出場）": dict(exit_mode="basket_usd", lot_multiplier=2.0),
    "C 等量加碼、整組+6美元出場": dict(exit_mode="basket_usd"),
    "D 風控版（×1.5、最多5層、整組停損30美元）": dict(exit_mode="basket_usd", lot_multiplier=1.5,
                                                 max_layers=5, basket_stop_usd=30.0),
    "E 嚴格風控（等量、最多3層、整組停損15美元、碰線出場）": dict(exit_mode="line", max_layers=3,
                                                        basket_stop_usd=15.0),
}

EDGE_SWEEP: list[tuple[str, dict]] = (
    [("A 原樣 點差0", dict(spread=0.0))]
    + [(f"A 原樣 點差{sp}", dict(spread=sp)) for sp in (0.1, 0.2, 0.3, 0.42)]
    + [(f"A 最多{n}層", dict(max_layers=n)) for n in (1, 2, 3, 5)]
    + [(f"A 整組停損{s}美元", dict(basket_stop_usd=float(s))) for s in (5, 10, 20, 40)]
    + [(f"A 只在UTC{a}-{b}點開新單", dict(trade_hours_utc=(a, b))) for a, b in ((0, 7), (7, 13), (13, 20), (20, 24))]
    + [("A 翻轉時平掉反向單", dict(hedge=False))]
    + [(f"等量 整組+{t}美元出場", dict(exit_mode="basket_usd", basket_target_usd=float(t))) for t in (2, 6, 20)]
    + [(f"×{m} 整組+6美元出場", dict(exit_mode="basket_usd", lot_multiplier=m)) for m in (1.5, 2.0)]
)


def md_table(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        out.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(out)


def month_starts(bars: pd.DataFrame) -> list[pd.Timestamp]:
    months = bars.index.tz_convert(None).to_period("M")
    first = bars.index[~months.duplicated()]
    return list(first[:-1])  # 最後一個月不足一個月，不當起點


def survival(bars: pd.DataFrame, sig: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    rows = []
    for st in month_starts(bars):
        r = run_backtest(bars.loc[st:], cfg, signals=sig.loc[st:])
        eq = r.equity; s = r.summary()
        d30 = eq.loc[: st + pd.Timedelta(days=30)].iloc[-1]
        rows.append({
            "起始": f"{st:%Y-%m}",
            "存活天數": round((eq.index[-1] - st).total_seconds() / 86400, 1),
            "是否爆倉": r.blown_at is not None,
            "30天報酬%": round((d30 / cfg.initial_equity - 1) * 100, 1),
            "期末報酬%": round((eq.iloc[-1] / cfg.initial_equity - 1) * 100, 1),
            "最大回撤%": s["最大回撤%(K棒內最差)"],
            "整組勝率%": s["整組勝率%"],
        })
    return pd.DataFrame(rows)


def edge_row(name: str, bars, sig, **kw) -> dict:
    r = run_backtest(bars, BacktestConfig(initial_equity=BIG, **kw), signals=sig)
    b = r.baskets
    dd = float((r.worst_equity - r.equity.cummax()).min())
    pf = b.pnl[b.pnl > 0].sum() / -b.pnl[b.pnl < 0].sum() if (b.pnl < 0).any() else np.inf
    return {"設定": name, "淨損益(美元)": round(float(r.equity.iloc[-1] - BIG), 0), "組數": len(b),
            "每組平均(美元)": round(float(b.pnl.mean()), 2), "勝率%": round(float((b.pnl > 0).mean()) * 100, 1),
            "獲利因子": round(float(pf), 2), "最大回撤含浮虧(美元)": round(dd, 0), "最大單組手數": round(float(b.lots.max()), 2)}


def min_capital(bars, sig, lo=1_000.0, hi=1_000_000.0, tol=2_000.0, **kw) -> tuple[float, float]:
    """二分搜尋：全期不爆倉、不被強平所需的最低本金與該本金下的報酬率。"""
    def ok(eq0):
        r = run_backtest(bars, BacktestConfig(initial_equity=eq0, **kw), signals=sig)
        return r.blown_at is None and r.stop_outs == 0, r
    good, r = ok(hi)
    if not good:
        return float("nan"), float("nan")
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if ok(mid)[0]:
            hi = mid
        else:
            lo = mid
    _, r = ok(hi)
    return hi, (float(r.equity.iloc[-1]) / hi - 1) * 100


def equity_html(bars, sig, path: Path) -> None:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=3, cols=1, shared_xaxes=False, vertical_spacing=0.08,
                        subplot_titles=("本金 1,000 美元、從 2026-01 開始（直到爆倉）",
                                        "等量加碼＋整組 +6 美元出場，本金 100 萬（看浮動盈虧）",
                                        "XAUUSD 收盤價"))
    for name, kw in VARIANTS.items():
        r = run_backtest(bars, BacktestConfig(**kw), signals=sig)
        e = r.equity.resample("1h").last().dropna()
        fig.add_trace(go.Scatter(x=e.index, y=e.values, name=name, mode="lines"), row=1, col=1)
    r = run_backtest(bars, BacktestConfig(initial_equity=BIG, exit_mode="basket_usd"), signals=sig)
    e = (r.equity - BIG).resample("1h").last().dropna()
    w = (r.worst_equity - BIG).resample("1h").min().dropna()
    fig.add_trace(go.Scatter(x=e.index, y=e.values, name="收盤淨損益", line=dict(color="#2a6")), row=2, col=1)
    fig.add_trace(go.Scatter(x=w.index, y=w.values, name="K棒內最差淨損益", line=dict(color="#c33", width=1)), row=2, col=1)
    px = bars.close.resample("1h").last().dropna()
    fig.add_trace(go.Scatter(x=px.index, y=px.values, name="金價", line=dict(color="#a80")), row=3, col=1)
    fig.update_layout(height=1100, title="黃金 1 分 K RSI 加碼策略回測", hovermode="x unified")
    fig.write_html(path, include_plotlyjs="cdn")


def main() -> None:
    REPORT_DIR.mkdir(exist_ok=True)
    bars = load_bars()
    sig = compute_signals(bars)

    surv = []
    for name, kw in VARIANTS.items():
        df = survival(bars, sig, BacktestConfig(**kw))
        df.insert(0, "做法", name)
        surv.append(df)
    surv = pd.concat(surv)
    surv.to_csv(REPORT_DIR / "survival_by_start_month.csv", index=False, encoding="utf-8-sig")

    edge = pd.DataFrame([edge_row(n, bars, sig, **kw) for n, kw in EDGE_SWEEP])
    edge.to_csv(REPORT_DIR / "edge_sweep.csv", index=False, encoding="utf-8-sig")

    cap, ret = min_capital(bars, sig, exit_mode="basket_usd")
    equity_html(bars, sig, REPORT_DIR / "equity_curves.html")

    agg = surv.groupby("做法", sort=False).agg(
        爆倉次數=("是否爆倉", "sum"), 起始月份數=("起始", "size"),
        存活天數中位數=("存活天數", "median"), 存活天數最長=("存活天數", "max"),
        整組勝率中位數=("整組勝率%", "median")).reset_index()
    lines = [
        "# 黃金 1 分 K RSI 加碼策略回測報告（自動產生）", "",
        f"- 資料：OKX XAU-USDT-SWAP 1 分 K，只保留現貨交易時段，{bars.index[0]:%Y-%m-%d} ～ {bars.index[-1]:%Y-%m-%d}，共 {len(bars):,} 根",
        f"- 指標訊號：{int((sig.signal != 0).sum()):,} 個（方向翻轉 {int(sig.is_flip.sum()):,} 個），平均每個交易日約 {int((sig.signal != 0).sum() / bars.index.normalize().nunique())} 個",
        "- 預設：本金 1,000 美元、每層起始 0.01 手、點差 0.30 美元、槓桿 1:500、保證金水位 50% 強平", "",
        "## 1. 存活分析（每個月月初開始，跑到爆倉或資料結束）", "",
        md_table(agg), "",
        "## 2. 期望值（本金 100 萬，不會爆倉，單純看每組單平均賺賠）", "",
        md_table(edge), "",
        "## 3. 等量加碼、整組 +6 美元出場：要撐過整段資料需要多少本金", "",
        f"以 0.01 手起跳，最低需要約 **{cap:,.0f} 美元**，該本金下期末報酬 **{ret:.1f}%**。", "",
        "詳細逐月結果見 survival_by_start_month.csv，權益曲線見 equity_curves.html。",
    ]
    (REPORT_DIR / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
