"""分盤研究：會員的下單時段、各盤波動，以及只在某一盤交易時的回測。

    python -m gold_grid.session_study

產出（gold_grid/reports/）：
- session_volatility_by_hour.csv：台灣時間每小時的波動與指標表現
- session_backtests.csv：資金管理 × 盤別 × 盤外處理方式 的期望值、存活分析與最低本金
- SESSION_REPORT.md：彙整報告
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from .backtest import BacktestConfig, run_backtest
from .data import SESSION_NAMES, load_bars, session_labels
from .experiments import BIG, REPORT_DIR, md_table, month_starts
from .indicator import compute_signals
from .research.trade_timezone import analyse as analyse_timezone

TW = pd.Timedelta(hours=8)

MONEY = {
    "A 指標原樣": dict(exit_mode="line"),
    "B 加碼×2、整組+6": dict(exit_mode="basket_usd", lot_multiplier=2.0),
    "C 等量、整組+6": dict(exit_mode="basket_usd"),
}
WINDOWS = {
    "全天": dict(),
    "亞洲盤": dict(sessions=("asia",)),
    "歐洲盤": dict(sessions=("europe",)),
    "美洲盤": dict(sessions=("us",)),
    "亞洲＋歐洲（避開美盤）": dict(sessions=("asia", "europe")),
    "會員時段（台灣 07–23 點）": dict(trade_hours_utc=(23, 15)),
}
MODES = {"open_only": "盤外照常加碼", "no_add": "盤外不加碼", "flatten": "盤末全部平倉"}

_BARS: pd.DataFrame | None = None
_SIG: pd.DataFrame | None = None


def _init() -> None:
    global _BARS, _SIG
    _BARS = load_bars()
    _SIG = compute_signals(_BARS)


def _cfg(money: str, window: str, mode: str, equity: float) -> BacktestConfig:
    return BacktestConfig(initial_equity=equity, session_mode=mode, **MONEY[money], **WINDOWS[window])


def _job(args: tuple[str, str, str]) -> dict:
    money, window, mode = args
    r = run_backtest(_BARS, _cfg(money, window, mode, BIG), signals=_SIG)
    b = r.baskets
    loss = -b.pnl[b.pnl < 0].sum()
    row = {
        "資金管理": money, "交易時段": window, "盤外處理": MODES[mode], "mode": mode,
        "淨損益": round(float(r.equity.iloc[-1] - BIG), 0), "組數": len(b),
        "每組平均": round(float(b.pnl.mean()), 2) if len(b) else 0.0,
        "勝率%": round(float((b.pnl > 0).mean()) * 100, 1) if len(b) else 0.0,
        "獲利因子": round(float(b.pnl[b.pnl > 0].sum() / loss), 2) if loss > 0 else np.inf,
        "最大回撤含浮虧": round(float((r.worst_equity - r.equity.cummax()).min()), 0),
        "最大單組手數": round(float(b.lots.max()), 2) if len(b) else 0.0,
        "盤末平倉組數": int((b.reason == "session_end").sum()),
        "盤末平倉平均": round(float(b.pnl[b.reason == "session_end"].mean()), 2)
        if (b.reason == "session_end").any() else np.nan,
        "大本金也被強平": r.stop_outs > 0 or r.blown_at is not None,
    }
    days, blown = [], 0
    for st in month_starts(_BARS):
        s = run_backtest(_BARS.loc[st:], _cfg(money, window, mode, 1000.0), signals=_SIG.loc[st:])
        days.append((s.equity.index[-1] - st).total_seconds() / 86400)
        blown += s.blown_at is not None
    row["1000美元爆倉次數"] = f"{blown}/{len(days)}"
    row["存活天數中位數"] = round(float(np.median(days)), 1)
    return row


def _min_capital(args: tuple[str, str, str, float]) -> tuple[tuple, float, float]:
    """二分搜尋：從任何一個月月初開始，都不被強平、不爆倉的最低本金，以及該本金下從 1 月起跑的報酬率。"""
    money, window, mode, max_dd = args
    starts = month_starts(_BARS)

    def ok(eq0: float) -> bool:
        for st in starts:
            r = run_backtest(_BARS.loc[st:], _cfg(money, window, mode, eq0), signals=_SIG.loc[st:])
            if r.blown_at is not None or r.stop_outs:
                return False
        return True

    lo, hi = 500.0, max(2_000.0, 3 * abs(max_dd))
    while not ok(hi):
        lo, hi = hi, hi * 2
        if hi > BIG:
            return args[:3], np.nan, np.nan
    while hi - lo > max(500.0, hi * 0.02):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    r = run_backtest(_BARS, _cfg(money, window, mode, hi), signals=_SIG)
    return args[:3], hi, (float(r.equity.iloc[-1]) / hi - 1) * 100


def _move_60m(bars: pd.DataFrame) -> np.ndarray:
    later = bars.close.reindex(bars.index + pd.Timedelta(minutes=60)).to_numpy()
    return np.abs(later - bars.close.to_numpy())


def hourly_table(bars: pd.DataFrame, sig: pd.DataFrame) -> pd.DataFrame:
    """台灣時間每小時：1 分 K 平均高低差、60 分鐘後平均漲跌幅、訊號數，以及指標原樣與等量 +6 的表現。"""
    tw_hour = (bars.index + TW).hour
    x = pd.DataFrame({"h": tw_hour, "rng": (bars.high - bars.low).to_numpy(),
                      "m60": _move_60m(bars),
                      "sig": sig.signal.to_numpy() != 0})
    lab = session_labels(bars.index)
    winter = (bars.index.month <= 2) | (bars.index.month >= 11)
    g = x.groupby("h").agg(**{"1分K平均高低差": ("rng", "mean"), "60分鐘平均漲跌幅": ("m60", "mean"),
                              "訊號數": ("sig", "sum")}).round(2)
    g["冬令盤別"] = pd.Series(lab[winter], index=tw_hour[winter]).groupby(level=0).agg(
        lambda s: SESSION_NAMES[s.mode().iloc[0]]).reindex(g.index).fillna("休市")
    a = run_backtest(bars, BacktestConfig(initial_equity=BIG), signals=sig).baskets
    a_h = (a.open_ts + TW).dt.hour
    g["A 每組平均損益"] = a.pnl.groupby(a_h).mean().round(2)
    g["A 勝率%"] = (a.pnl.gt(0).groupby(a_h).mean() * 100).round(1)
    c = run_backtest(bars, BacktestConfig(initial_equity=BIG, exit_mode="basket_usd"), signals=sig).baskets
    c_h = (c.open_ts + TW).dt.hour
    g["C 平均持有分鐘"] = ((c.close_ts - c.open_ts).dt.total_seconds() / 60).groupby(c_h).mean().round(0)
    g["C 最大浮虧"] = c.mae.groupby(c_h).min().round(0)
    g["C 浮虧超過100美元的比例%"] = (c.mae.lt(-100).groupby(c_h).mean() * 100).round(1)
    g.index.name = "台灣時間(時)"
    return g.reset_index()


def session_volatility(bars: pd.DataFrame, sig: pd.DataFrame) -> pd.DataFrame:
    lab = session_labels(bars.index)
    x = pd.DataFrame({"盤別": [SESSION_NAMES[s] for s in lab], "rng": (bars.high - bars.low).to_numpy(),
                      "m60": _move_60m(bars),
                      "sig": sig.signal.to_numpy() != 0})
    g = x.groupby("盤別").agg(**{"K棒數": ("rng", "size"), "1分K平均高低差": ("rng", "mean"),
                               "60分鐘平均漲跌幅": ("m60", "mean"), "訊號數": ("sig", "sum")}).round(2)
    return g.reindex(["亞洲盤", "歐洲盤", "美洲盤"]).reset_index()


def main() -> None:
    REPORT_DIR.mkdir(exist_ok=True)
    tz = analyse_timezone()
    _init()
    bars, sig = _BARS, _SIG

    hourly = hourly_table(bars, sig)
    hourly.to_csv(REPORT_DIR / "session_volatility_by_hour.csv", index=False, encoding="utf-8-sig")
    vol = session_volatility(bars, sig)

    jobs = [(m, w, md) for m in MONEY for w in WINDOWS for md in MODES if not (w == "全天" and md != "open_only")]
    workers = min(4, os.cpu_count() or 1)
    with ProcessPoolExecutor(workers, initializer=_init) as ex:
        rows = list(ex.map(_job, jobs))
        res = pd.DataFrame(rows)
        need = [tuple(r) for r in res.loc[(res["淨損益"] > 0) & ~res["大本金也被強平"],
                                          ["資金管理", "交易時段", "mode", "最大回撤含浮虧"]].itertuples(index=False)]
        caps = {a: (c, ret) for a, c, ret in ex.map(_min_capital, need)}
    keys = list(zip(res["資金管理"], res["交易時段"], res["mode"]))
    res["最低本金"] = [round(caps[k][0], -2) if k in caps else np.nan for k in keys]
    res["該本金1月起報酬%"] = [round(caps[k][1], 1) if k in caps else np.nan for k in keys]
    res = res.drop(columns=["mode"])
    res.loc[res["交易時段"] == "全天", "盤外處理"] = "—"
    res.to_csv(REPORT_DIR / "session_backtests.csv", index=False, encoding="utf-8-sig")
    write_report(tz, vol, hourly, res)
    print((REPORT_DIR / "SESSION_REPORT.md").read_text())


def write_report(tz: dict, vol: pd.DataFrame, hourly: pd.DataFrame, res: pd.DataFrame) -> None:
    fit = tz["fit"][["伺服器時區", "對上筆數", "總筆數", "命中率%"]]
    tr = tz["trades"]
    off = tz["best_offset"]
    hours_close = tr.tw_close.dt.hour.value_counts().reindex(range(24), fill_value=0)
    hours_open = tr.tw_open.dropna().dt.hour.value_counts().reindex(range(24), fill_value=0)
    member = pd.DataFrame({"台灣時間(時)": range(24), "平倉筆數": hours_close.values, "推估進場筆數": hours_open.values})
    cols = ["資金管理", "交易時段", "盤外處理", "淨損益", "組數", "每組平均", "勝率%", "獲利因子",
            "最大回撤含浮虧", "最大單組手數", "1000美元爆倉次數", "存活天數中位數", "最低本金", "該本金1月起報酬%"]
    parts = [
        "# 分盤研究：會員下單時段與只做某一盤的回測（自動產生）", "",
        "## 1. 會員下單時間是哪個時區", "",
        "假設券商伺服器時間 = UTC + h，把影片中每筆平倉時間換成 UTC，檢查平倉價（加上當天基差）"
        "是否落在那一分鐘 OKX K 棒的高低之間：", "",
        md_table(fit), "",
        f"**結論：MT5 上的時間是券商伺服器時間 UTC{off:+d}，不是台灣時間；台灣時間 = 伺服器時間 + {8 - off} 小時。**"
        "（TradingView 截圖則是台灣時間 UTC+8。）", "",
        f"推估進場時間：{tr.tw_open.notna().sum()}/{len(tr)} 筆可對上指標訊號，持有時間中位數 "
        f"{((tr.utc_close - tr.utc_open).dt.total_seconds() / 60).median():.0f} 分鐘。", "",
        md_table(member), "",
        "## 2. 各盤波動（2026 全年，盤別依當地時間切分並處理夏令時間）", "",
        md_table(vol), "",
        "### 台灣時間每小時", "",
        md_table(hourly), "",
        "## 3. 只在某一盤交易的回測", "",
        "- 期望值欄位（淨損益～最大單組手數）用 100 萬本金跑全年，不會爆倉，單純看每組單賺賠",
        "- 「1000美元爆倉次數／存活天數中位數」：本金 1,000 美元、0.01 手起跳，從每個月月初開始",
        "- 「最低本金」：0.01 手起跳，從任何一個月月初開始都不會被強平的最低本金；"
        "只對期望值為正、且 100 萬本金沒被強平的組合搜尋", "",
        md_table(res[cols]), "",
    ]
    (REPORT_DIR / "SESSION_REPORT.md").write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    main()
