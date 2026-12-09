"""用影片成交的平倉價反推券商 MT5 伺服器時區，換算成台灣時間。

做法：假設伺服器時間 = UTC + h，把每筆平倉時間換成 UTC，找出那一分鐘的 OKX K 棒，
檢查「平倉價 + 當天基差」有沒有落在 K 棒高低之間。基差每天不同，所以每天各自找最佳值。
時區猜對時幾乎每筆都對得上，猜錯時只有零星巧合。

    python -m gold_grid.research.trade_timezone
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..data import load_bars
from ..indicator import compute_signals

TRADES = Path(__file__).resolve().parent / "video_trades.csv"
TW = pd.Timedelta(hours=8)


def load_trades(main_broker_only: bool = True) -> pd.DataFrame:
    tr = pd.read_csv(TRADES, dtype={"frame": str})
    if main_broker_only:
        tr = tr[tr.frame != "02"].copy()  # 第 02 格是另一家券商，只有一天 7 筆，無法判定時區
    tr["server_close"] = pd.to_datetime(tr.date + " " + tr.time, format="%Y.%m.%d %H:%M:%S")
    return tr.reset_index(drop=True)


def _best_basis(px, lo, hi, tol, grid=np.arange(0, 12.01, 0.05)) -> tuple[int, float]:
    hits = [int(((px + b >= lo - tol) & (px + b <= hi + tol)).sum()) for b in grid]
    k = int(np.argmax(hits))
    return hits[k], float(grid[k])


def fit_offsets(trades: pd.DataFrame, raw: pd.DataFrame, offsets=range(-3, 10), tol: float = 0.25) -> pd.DataFrame:
    rows = []
    for off in offsets:
        t = (trades.server_close - pd.Timedelta(hours=off)).dt.floor("min").dt.tz_localize("UTC")
        lo = raw.low.reindex(t).to_numpy(); hi = raw.high.reindex(t).to_numpy()
        px = trades.close.to_numpy(); day = trades.date.to_numpy()
        hit, basis = 0, {}
        for d in np.unique(day):
            m = (day == d) & ~np.isnan(hi)
            if m.any():
                h, b = _best_basis(px[m], lo[m], hi[m], tol)
                hit += h; basis[d] = b
        rows.append({"伺服器時區": f"UTC{off:+d}", "對上筆數": hit, "總筆數": len(trades),
                     "命中率%": round(hit / len(trades) * 100, 1), "offset": off, "basis": basis})
    return pd.DataFrame(rows)


def estimate_entries(trades: pd.DataFrame, bars: pd.DataFrame, basis: dict, server_offset: int = 1,
                     tol: float = 1.0, lookback: str = "12h") -> pd.Series:
    """每筆單往回找最近一個同方向、價位對得上的指標訊號，當作進場時間（UTC）。對不上的是 NaT。"""
    sig = compute_signals(bars)
    s = sig[sig.signal != 0].assign(px=bars.close)
    utc_close = (trades.server_close - pd.Timedelta(hours=server_offset)).dt.tz_localize("UTC")
    out = []
    for r, tc in zip(trades.itertuples(), utc_close):
        side = 1 if r.side == "buy" else -1
        c = s[(s.signal == side) & (s.index <= tc) & (s.index >= tc - pd.Timedelta(lookback))]
        d = np.abs(c.px.to_numpy() - basis.get(r.date, np.nan) - r.open)
        ok = np.where(d <= tol)[0]
        out.append(c.index[ok[-1]] if len(ok) else pd.NaT)
    return pd.Series(pd.to_datetime(out, utc=True), index=trades.index)


def analyse() -> dict:
    tr = load_trades()
    start = (tr.server_close.min() - pd.Timedelta(days=3)).strftime("%Y-%m-%d")
    raw = load_bars(start=start, spot_hours_only=False)
    fit = fit_offsets(tr, raw)
    best = fit.loc[fit["對上筆數"].idxmax()]
    off = int(best.offset)
    tr["utc_close"] = (tr.server_close - pd.Timedelta(hours=off)).dt.tz_localize("UTC")
    tr["tw_close"] = tr.utc_close + TW
    tr["utc_open"] = estimate_entries(tr, load_bars(start=start), best.basis, server_offset=off)
    tr["tw_open"] = tr.utc_open + TW
    return {"fit": fit, "best_offset": off, "basis": best.basis, "trades": tr}


def main() -> None:
    a = analyse()
    print(a["fit"][["伺服器時區", "對上筆數", "總筆數", "命中率%"]].to_string(index=False))
    print(f"\n最佳：伺服器 = UTC{a['best_offset']:+d}，台灣時間 = 伺服器時間 + {8 - a['best_offset']} 小時")
    print("每日基差（OKX − 券商）：", a["basis"])
    tr = a["trades"]
    print("平倉（台灣時間）小時分布：", tr.tw_close.dt.hour.value_counts().sort_index().to_dict())
    print(f"推估進場時間：{tr.utc_open.notna().sum()}/{len(tr)} 筆對得上訊號，"
          f"持有時間中位數 {((tr.utc_close - tr.utc_open).dt.total_seconds() / 60).median():.0f} 分鐘")
    print("進場（台灣時間）小時分布：", tr.tw_open.dropna().dt.hour.value_counts().sort_index().to_dict())


if __name__ == "__main__":
    main()
