"""重現「指標反推」的證據：用 gold_grid.indicator 在 OKX 1 分 K 上算訊號，
與影片中兩張 TradingView 截圖數位化後的訊號、停利點狀線比較。

截圖時間由 K 線形狀比對得出（TradingView 時區 UTC+8）：
- 圖 A：2026-12-01 22:00（UTC 14:00），OKX 比 TradingView「Gold」高 7.00
- 圖 B：2026-12-04 20:15（UTC 12:15），OKX 比 TradingView「Gold」高 8.05
k = 相對截圖時間軸基準 K 棒的分鐘數；價位已換算成 TradingView 報價。

用法：python -m gold_grid.research.verify_screenshots
"""
from __future__ import annotations

import pandas as pd

from gold_grid.data import load_bars
from gold_grid.indicator import IndicatorParams, compute_signals

SCREENSHOTS = {
    "圖A 2026-12-01 22:00(UTC+8)": dict(
        t0="2026-12-01 14:00", basis=7.00, window=(-11, 24),  # k=25 是截圖當下尚未收盤的 K 棒
        buys={-5: 3648.00, 0: 3646.43, 4: 3644.63, 8: 3641.84},
        sells={-9: 3647.45, 20: 3640.02}),
    "圖B 2026-12-04 20:15(UTC+8)": dict(
        t0="2026-12-04 12:15", basis=8.05, window=(-10, 21),
        buys={-5: 3656.67, -1: 3655.49, 7: 3651.00, 9: 3649.98},  # 第一個▲在 -6/-5 之間（圖較模糊）
        sells={}),
}


def verify(params: IndicatorParams = IndicatorParams()) -> pd.DataFrame:
    bars = load_bars(start="2026-11-20", end="2026-12-06")
    sig = compute_signals(bars, params)
    rows = []
    for name, ch in SCREENSHOTS.items():
        t0 = pd.Timestamp(ch["t0"], tz="UTC")
        k = ((bars.index - t0) / pd.Timedelta("1min")).astype(int)
        w = (k >= ch["window"][0]) & (k <= ch["window"][1])
        pred = {int(kk): (int(s), float(tp) - ch["basis"])
                for kk, s, tp in zip(k[w], sig.signal[w], sig.tp_line[w]) if s != 0}
        truth = {**{kk: (1, v) for kk, v in ch["buys"].items()}, **{kk: (-1, v) for kk, v in ch["sells"].items()}}
        for kk in sorted(set(pred) | set(truth)):
            p = pred.get(kk); t = truth.get(kk)
            # 圖B 第一個訊號容許 ±1 根
            if p is None and t is not None and name.startswith("圖B") and kk == -5 and pred.get(-6):
                p = pred[-6]
            if t is None and name.startswith("圖B") and kk == -6 and -5 in truth:
                continue
            rows.append({
                "截圖": name, "k": kk,
                "截圖訊號": {1: "買", -1: "賣"}.get(t[0], "") if t else "",
                "模型訊號": {1: "買", -1: "賣"}.get(p[0], "") if p else "",
                "截圖停利線": round(t[1], 2) if t else None,
                "模型停利線": round(p[1], 2) if p else None,
                "停利線誤差": round(p[1] - t[1], 2) if (p and t) else None,
            })
    return pd.DataFrame(rows)


def main() -> None:
    df = verify()
    pd.set_option("display.width", 200)
    print(df.to_string(index=False))
    hit = ((df.截圖訊號 != "") & (df.截圖訊號 == df.模型訊號)).sum()
    tot = (df.截圖訊號 != "").sum()
    fp = ((df.截圖訊號 == "") & (df.模型訊號 != "")).sum()
    print(f"\n訊號命中 {hit}/{tot}，多出的訊號 {fp} 個；停利線平均絕對誤差 {df.停利線誤差.abs().mean():.3f} 美元")


if __name__ == "__main__":
    main()
